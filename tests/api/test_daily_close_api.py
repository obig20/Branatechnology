"""
tests/api/test_daily_close_api.py

Integration tests for End-of-Day Daily Close Reconciliation & AI Variance Briefing.
Enforces:
  - Rule 1: Integer Santim BigInteger calculations across expected, counted, and variances.
  - Rule 2: Evidence Ladder (L2 verified digital vs L3 cash).
  - Rule 3 & 8: PostgreSQL Multi-Tenant RLS isolation.
  - Rule 4: Append-only audit events logged to events table (daily_close.completed).
  - Day-Lock & Idempotency: Duplicate submissions rejected with 409 Conflict.
  - RBAC variance approval threshold: Variances exceeding 50.00 ETB require manager/owner.
  - 3-Part AI Decision Briefing (What Happened, Why, What To Do Tomorrow).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, receive_stock
from app.kernel.enums import EvidenceLevel, InvoiceState, PaymentState
from app.kernel.models import Event, Invoice, PaymentLine, Product, Retailer, User, Warehouse
from app.kernel.pos import POSItemInput, POSTenderInput, execute_pos_checkout
from app.kernel.sales import record_credit_sale
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture
def auth_client_owner(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


@pytest.fixture
def auth_client_cashier(client: TestClient, db_session: Session, cashier_user_a: User) -> TestClient:
    authenticate_client(client, db_session, cashier_user_a)
    return client


@pytest.fixture
def auth_client_tenant_b(client: TestClient, db_session: Session, owner_user_b: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_b)
    return client


def _setup_daily_close_data(db_session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, shift_date: date):
    set_tenant(db_session, tenant_id)

    # 1. Warehouse & Product
    wh = db_session.execute(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.code == "WH-DC")
    ).scalar_one_or_none()
    if not wh:
        wh = create_warehouse(db_session, tenant_id=tenant_id, code="WH-DC", name="DC Warehouse", is_primary=True)

    prod = db_session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.sku == "DC-SKU-1")
    ).scalar_one_or_none()
    if not prod:
        prod = create_product(
            db_session,
            tenant_id=tenant_id,
            sku="DC-SKU-1",
            barcode="7771234567890",
            name="Daily Close Sugar 5kg",
            selling_price_santim=50000,  # 500.00 ETB
            cost_price_santim=40000,
            min_stock_level=5,
        )
        receive_stock(
            db_session,
            tenant_id=tenant_id,
            product_id=prod.id,
            warehouse_id=wh.id,
            quantity=50,
            unit_cost_santim=40000,
            actor_id=user_id,
        )

    # 2. Customer
    cust = db_session.execute(
        select(Retailer).where(Retailer.tenant_id == tenant_id, Retailer.name == "DC Retailer")
    ).scalar_one_or_none()
    if not cust:
        cust = Retailer(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            name="DC Retailer",
            phone="+251911998877",
            created_at=datetime.now(timezone.utc),
        )
        db_session.add(cust)
        db_session.flush()

    # 3. POS Checkout on shift_date:
    # 2x Sugar = 1,000 ETB (100,000 santim)
    # Split: Cash 400 ETB + Telebirr 350 ETB + Credit 250 ETB
    execute_pos_checkout(
        db_session,
        tenant_id=tenant_id,
        user_id=user_id,
        user_role="owner",
        idempotency_key=f"dc-pos-{uuid.uuid4().hex[:8]}",
        items=[POSItemInput(product_id=prod.id, quantity=2, unit_price_santim=50000)],
        tenders=[
            POSTenderInput(payment_method="cash", amount_santim=40000),
            POSTenderInput(payment_method="telebirr", amount_santim=35000, reference="TB-REF-9900"),
            POSTenderInput(payment_method="credit", amount_santim=25000),
        ],
        retailer_id=cust.id,
        checkout_date=shift_date,
    )

    # 4. In-person Cash credit repayment collected today: 150 ETB (15,000 santim)
    repay_line = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        amount_santim=15000,
        value_date=shift_date,
        state=PaymentState.CONFIRMED.value,
        evidence_level=EvidenceLevel.L3.value,
        source_ref="REPAY-CASH-001",
        created_at=datetime.combine(shift_date, datetime.min.time(), tzinfo=timezone.utc),
    )
    db_session.add(repay_line)
    db_session.commit()

    return prod, cust


def test_daily_close_preview_aggregates_pos_and_repayments(
    auth_client_owner: TestClient, db_session: Session, tenant_a, owner_user_a
):
    today = datetime.now(timezone.utc).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, today)

    res = auth_client_owner.get(f"/api/v1/daily-close/preview?shift_date={today.isoformat()}")
    assert res.status_code == 200, res.text
    data = res.json()

    # Expected Cash: 400 (from POS) + 150 (from Cash Repayment) = 550 ETB
    assert data["expectedCashEtb"] == 550.0
    # Expected Telebirr: 350 ETB
    assert data["expectedTelebirrEtb"] == 350.0
    # Digital L2 verified count: 1
    assert data["digitalL2VerifiedCount"] == 1
    # Credit Issued: 250 ETB, Repaid: 150 ETB -> Net delta: 100 ETB
    assert data["creditIssuedEtb"] == 250.0
    assert data["creditRepaidEtb"] == 150.0
    assert data["netReceivablesDeltaEtb"] == 100.0
    assert data["isAlreadyClosed"] is False


def test_daily_close_submit_balanced_success(
    auth_client_owner: TestClient, db_session: Session, tenant_a, owner_user_a
):
    today = datetime.now(timezone.utc).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, today)

    # Preview says expected cash is 550 ETB
    idemp_key = f"close-balanced-{uuid.uuid4().hex}"
    payload = {
        "idempotencyKey": idemp_key,
        "shiftDate": today.isoformat(),
        "countedCashEtb": 550.0,
    }

    res = auth_client_owner.post("/api/v1/daily-close/submit", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["ok"] is True
    assert data["countedCashEtb"] == 550.0
    assert data["cashVarianceEtb"] == 0.0

    # Rule 4: Verify append-only event
    set_tenant(db_session, tenant_a.id)
    ev = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "daily_close.completed",
        ).order_by(Event.created_at.desc())
    ).scalars().first()

    assert ev is not None
    assert ev.payload["shift_date"] == today.isoformat()
    assert ev.payload["counted_cash_santim"] == 55000
    assert ev.payload["cash_variance_santim"] == 0


def test_daily_close_double_close_lock(
    auth_client_owner: TestClient, db_session: Session, tenant_a, owner_user_a
):
    today = datetime.now(timezone.utc).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, today)

    payload = {
        "idempotencyKey": f"close-first-{uuid.uuid4().hex}",
        "shiftDate": today.isoformat(),
        "countedCashEtb": 550.0,
    }
    res1 = auth_client_owner.post("/api/v1/daily-close/submit", json=payload)
    assert res1.status_code == 200

    # Second submission on same date -> 409 Conflict
    payload2 = {
        "idempotencyKey": f"close-second-{uuid.uuid4().hex}",
        "shiftDate": today.isoformat(),
        "countedCashEtb": 550.0,
    }
    res2 = auth_client_owner.post("/api/v1/daily-close/submit", json=payload2)
    assert res2.status_code == 409
    assert "already completed" in res2.json()["detail"].lower()


def test_daily_close_variance_cashier_forbidden(
    auth_client_cashier: TestClient,
    db_session: Session,
    tenant_a,
    owner_user_a,
):
    target_date = (datetime.now(timezone.utc) - timedelta(days=2)).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, target_date)

    # Cashier attempts with large variance (> 50 ETB) -> 403 Forbidden
    payload = {
        "idempotencyKey": f"close-cashier-{uuid.uuid4().hex}",
        "shiftDate": target_date.isoformat(),
        "countedCashEtb": 480.0,
        "varianceReasonNote": "Cashier saw variance",
    }
    res_cashier = auth_client_cashier.post("/api/v1/daily-close/submit", json=payload)
    assert res_cashier.status_code == 403, res_cashier.text
    assert "manager or owner approval is required" in res_cashier.json()["detail"].lower()


def test_daily_close_variance_owner_note_required_and_succeeds(
    auth_client_owner: TestClient,
    db_session: Session,
    tenant_a,
    owner_user_a,
):
    target_date = (datetime.now(timezone.utc) - timedelta(days=3)).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, target_date)

    # 1. Owner attempts without note -> 422 Unprocessable Entity
    payload_owner_no_note = {
        "idempotencyKey": f"close-owner-nonote-{uuid.uuid4().hex}",
        "shiftDate": target_date.isoformat(),
        "countedCashEtb": 480.0,
        "varianceReasonNote": "",
    }
    res_owner_no_note = auth_client_owner.post("/api/v1/daily-close/submit", json=payload_owner_no_note)
    assert res_owner_no_note.status_code == 422, res_owner_no_note.text

    # 2. Owner submits with valid reason note -> 200 OK
    payload_owner_valid = {
        "idempotencyKey": f"close-owner-valid-{uuid.uuid4().hex}",
        "shiftDate": target_date.isoformat(),
        "countedCashEtb": 480.0,
        "varianceReasonNote": "70 ETB spent on shop utility tea/coffee petty cash",
    }
    res_owner_ok = auth_client_owner.post("/api/v1/daily-close/submit", json=payload_owner_valid)
    assert res_owner_ok.status_code == 200, res_owner_ok.text
    data = res_owner_ok.json()
    assert data["cashVarianceEtb"] == -70.0
    assert "petty cash" in data["varianceReasonNote"]


def test_daily_close_multi_tenant_isolation(
    auth_client_owner: TestClient,
    auth_client_tenant_b: TestClient,
    db_session: Session,
    tenant_a,
    tenant_b,
    owner_user_a,
    owner_user_b,
):
    target_date = (datetime.now(timezone.utc) - timedelta(days=3)).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, target_date)

    # Tenant A closes day
    auth_client_owner.post(
        "/api/v1/daily-close/submit",
        json={
            "idempotencyKey": f"close-tenant-a-{uuid.uuid4().hex}",
            "shiftDate": target_date.isoformat(),
            "countedCashEtb": 550.0,
        },
    )

    # Tenant B requests preview for the same date -> should see empty/zero and NOT closed
    res_b = auth_client_tenant_b.get(f"/api/v1/daily-close/preview?shift_date={target_date.isoformat()}")
    assert res_b.status_code == 200
    data_b = res_b.json()
    assert data_b["isAlreadyClosed"] is False
    assert data_b["expectedCashEtb"] == 0.0


def test_daily_close_3part_briefing(
    auth_client_owner: TestClient, db_session: Session, tenant_a, owner_user_a
):
    today = datetime.now(timezone.utc).date()
    _setup_daily_close_data(db_session, tenant_a.id, owner_user_a.id, today)

    res = auth_client_owner.get(f"/api/v1/daily-close/briefing?shift_date={today.isoformat()}")
    assert res.status_code == 200, res.text
    data = res.json()

    assert "ethiopianDate" in data and "ዓ.ም." in data["ethiopianDate"]
    assert "ethiopianDateBilingual" in data and today.strftime("%b") in data["ethiopianDateBilingual"]

    # Part 1: What Happened Today
    what = data["whatHappened"]
    assert what["shiftDate"] == today.isoformat()
    assert what["grossSalesEtb"] > 0
    assert "varianceStatus" in what

    # Part 2: Why It Happened
    why = data["whyItHappened"]
    assert len(why["topRevenueSkus"]) >= 1
    assert "cashVarianceNarrative" in why
    assert "creditExpansionNarrative" in why
    assert "tenderMixNarrative" in why

    # Part 3: What To Do Tomorrow
    tomorrow = data["whatToDoTomorrow"]
    actions = tomorrow["prioritizedActions"]
    assert len(actions) >= 1
    for act in actions:
        assert act["priority"] in (1, 2, 3)
        assert act["category"] in ("INVENTORY", "CREDIT_COLLECTION", "LIQUIDITY_AUDIT")
        assert act["urgency"] in ("HIGH", "MEDIUM", "INFO")
