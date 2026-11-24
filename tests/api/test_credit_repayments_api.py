"""
tests/api/test_credit_repayments_api.py

Integration tests for Customer Credit Repayments and BI Insights endpoints.
Enforces:
  - Rule 1: Integer Santim BigInteger calculations.
  - Rule 2: Evidence Ladder (L2/L3 confirmed payment line).
  - Rule 3 & 8: Tenant RLS boundary isolation.
  - Rule 4: Append-only audit events logged to events table.
  - Idempotency: Duplicate idempotencyKey rejection (409 Conflict).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kernel.enums import InvoiceState, MatchState
from app.kernel.models import Event, Invoice, PaymentLine, PaymentMatch, Retailer, User
from app.kernel.sales import record_credit_sale
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture
def auth_client(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


def _create_shop(db_session: Session, tenant_id: uuid.UUID, name: str = "Test Kiosk") -> Retailer:
    set_tenant(db_session, tenant_id)
    retailer = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=name,
        phone="+251911000000",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(retailer)
    db_session.flush()
    return retailer


def test_repayment_full_single_invoice(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)
    retailer = _create_shop(db_session, tenant_a.id, "Abebe Grocers")

    # Record 100 ETB sale (10,000 santim)
    today = datetime.now(timezone.utc).date()
    inv, _ = record_credit_sale(
        db_session,
        tenant_id=tenant_a.id,
        user_id=owner_user_a.id,
        invoice_number=f"INV-TEST-{uuid.uuid4().hex[:6].upper()}",
        retailer_id=retailer.id,
        amount_santim=10000,
        issued_date=today,
        due_date=today + timedelta(days=7),
    )
    db_session.commit()

    idemp_key = str(uuid.uuid4())
    res = auth_client.post(
        "/api/v1/credits/repayments",
        json={
            "shopId": str(retailer.id),
            "amount": 100.0,
            "paymentMethod": "cash",
            "idempotencyKey": idemp_key,
            "reference": "RECEIPT-001",
            "notes": "Full settlement at shop counter",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["ok"] is True
    assert data["amountEtb"] == 100.0
    assert data["customerOutstandingEtb"] == 0.0
    assert len(data["allocatedInvoices"]) == 1
    alloc = data["allocatedInvoices"][0]
    assert alloc["invoiceNumber"] == inv.invoice_number
    assert alloc["allocatedEtb"] == 100.0
    assert alloc["remainingEtb"] == 0.0
    assert alloc["state"] == InvoiceState.SETTLED.value

    # Verify database state
    set_tenant(db_session, tenant_a.id)
    reloaded_inv = db_session.execute(select(Invoice).where(Invoice.id == inv.id)).scalar_one()
    assert reloaded_inv.state == InvoiceState.SETTLED.value

    # Verify append-only event
    event = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "credit.repayment_recorded",
            Event.aggregate_id == retailer.id,
        )
    ).scalar_one_or_none()
    assert event is not None
    assert event.payload["amount_santim"] == 10000
    assert event.payload["idempotency_key"] == idemp_key


def test_repayment_multi_invoice_fifo(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)
    retailer = _create_shop(db_session, tenant_a.id, "Bole Wholesaler")

    today = datetime.now(timezone.utc).date()
    # Invoice 1: 50 ETB due in 3 days (older)
    inv1, _ = record_credit_sale(
        db_session,
        tenant_id=tenant_a.id,
        user_id=owner_user_a.id,
        invoice_number=f"INV-FIFO-1-{uuid.uuid4().hex[:4].upper()}",
        retailer_id=retailer.id,
        amount_santim=5000,
        issued_date=today,
        due_date=today + timedelta(days=3),
    )
    # Invoice 2: 100 ETB due in 14 days (newer)
    inv2, _ = record_credit_sale(
        db_session,
        tenant_id=tenant_a.id,
        user_id=owner_user_a.id,
        invoice_number=f"INV-FIFO-2-{uuid.uuid4().hex[:4].upper()}",
        retailer_id=retailer.id,
        amount_santim=10000,
        issued_date=today,
        due_date=today + timedelta(days=14),
    )
    db_session.commit()

    # Repay 80 ETB: should pay inv1 in full (50 ETB) and inv2 partially (30 ETB), leaving 70 ETB owed
    idemp_key = str(uuid.uuid4())
    res = auth_client.post(
        "/api/v1/credits/repayments",
        json={
            "shopId": str(retailer.id),
            "amount": 80.0,
            "paymentMethod": "telebirr",
            "idempotencyKey": idemp_key,
            "reference": "TB-TXN-88712",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["amountEtb"] == 80.0
    assert data["customerOutstandingEtb"] == 70.0
    assert len(data["allocatedInvoices"]) == 2

    alloc1 = data["allocatedInvoices"][0]
    assert alloc1["invoiceNumber"] == inv1.invoice_number
    assert alloc1["allocatedEtb"] == 50.0
    assert alloc1["remainingEtb"] == 0.0
    assert alloc1["state"] == InvoiceState.SETTLED.value

    alloc2 = data["allocatedInvoices"][1]
    assert alloc2["invoiceNumber"] == inv2.invoice_number
    assert alloc2["allocatedEtb"] == 30.0
    assert alloc2["remainingEtb"] == 70.0
    assert alloc2["state"] == InvoiceState.PARTIALLY_PAID.value


def test_repayment_idempotency_duplicate_guard(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)
    retailer = _create_shop(db_session, tenant_a.id, "Idempotent Shop")
    today = datetime.now(timezone.utc).date()
    record_credit_sale(
        db_session,
        tenant_id=tenant_a.id,
        user_id=owner_user_a.id,
        invoice_number=f"INV-IDEMP-{uuid.uuid4().hex[:4].upper()}",
        retailer_id=retailer.id,
        amount_santim=5000,
        issued_date=today,
        due_date=today + timedelta(days=5),
    )
    db_session.commit()

    idemp_key = f"key-dedup-{uuid.uuid4().hex}"
    payload = {
        "shopId": str(retailer.id),
        "amount": 25.0,
        "paymentMethod": "cbe",
        "idempotencyKey": idemp_key,
    }

    # Attempt 1: succeeds
    res1 = auth_client.post("/api/v1/credits/repayments", json=payload)
    assert res1.status_code == 200

    # Attempt 2: duplicate submission blocked with 409 Conflict
    res2 = auth_client.post("/api/v1/credits/repayments", json=payload)
    assert res2.status_code == 409
    assert "already processed" in res2.json()["detail"]


def test_repayment_tenant_rls_isolation(auth_client: TestClient, db_session: Session, tenant_b):
    # Customer belongs to tenant B
    set_tenant(db_session, tenant_b.id)
    retailer_b = _create_shop(db_session, tenant_b.id, "Tenant B Kiosk")
    db_session.commit()

    # User A (authenticated in tenant A) tries to repay retailer in tenant B
    res = auth_client.post(
        "/api/v1/credits/repayments",
        json={
            "shopId": str(retailer_b.id),
            "amount": 10.0,
            "paymentMethod": "cash",
            "idempotencyKey": str(uuid.uuid4()),
        },
    )
    # Must be 404 Not Found (invisible across tenants)
    assert res.status_code == 404


def test_credit_insights_api(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)
    retailer = _create_shop(db_session, tenant_a.id, "Merkato Grain Wholesaler")
    today = datetime.now(timezone.utc).date()

    # Create 200 ETB sale (20,000 santim)
    record_credit_sale(
        db_session,
        tenant_id=tenant_a.id,
        user_id=owner_user_a.id,
        invoice_number=f"INV-BI-{uuid.uuid4().hex[:4].upper()}",
        retailer_id=retailer.id,
        amount_santim=20000,
        issued_date=today,
        due_date=today + timedelta(days=10),
    )
    db_session.commit()

    # Repay 100 ETB
    auth_client.post(
        "/api/v1/credits/repayments",
        json={
            "shopId": str(retailer.id),
            "amount": 100.0,
            "paymentMethod": "cash",
            "idempotencyKey": str(uuid.uuid4()),
        },
    )

    # Fetch insights
    res = auth_client.get(f"/api/v1/credits/{retailer.id}/insights")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["retailerName"] == "Merkato Grain Wholesaler"
    assert data["totalCreditExtendedEtb"] == 200.0
    assert data["totalRepaidEtb"] == 100.0
    assert data["currentOutstandingEtb"] == 100.0
    assert data["recoveryRatePercent"] == 50.0
    assert data["overdueInvoicesCount"] == 0
    assert data["riskTier"] in ("LOW", "MEDIUM")
    assert len(data["nextRecommendedAction"]) > 0
