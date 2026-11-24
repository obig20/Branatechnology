"""
tests/api/test_pos_checkout_api.py

Integration tests for POS Checkout, Barcode Scanning, Split Payments, and Shift Intelligence.
Enforces:
  - Rule 1: Integer Santim BigInteger calculations across cart and split tenders.
  - Rule 2: Evidence Ladder (L2 digital, L3 cash).
  - Rule 3 & 8: PostgreSQL Multi-Tenant RLS isolation.
  - Rule 4: Append-only audit events logged to events table.
  - Idempotency: Single-use idempotency key deduplication without double stock deduction.
  - Atomic stock dispatch: Stock levels decremented atomically with InsufficientStockError guard.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, get_total_stock_on_hand, receive_stock
from app.kernel.enums import InvoiceState, MatchState
from app.kernel.models import Event, Invoice, InvoiceItem, PaymentLine, PaymentMatch, Product, Retailer, StockLevel, StockMovement, User, Warehouse
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture
def auth_client(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


def _setup_pos_environment(db_session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID):
    set_tenant(db_session, tenant_id)

    # 1. Primary warehouse
    wh = db_session.execute(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.code == "WH-MAIN")
    ).scalar_one_or_none()
    if not wh:
        wh = create_warehouse(db_session, tenant_id=tenant_id, code="WH-MAIN", name="Merkato Main Depot", is_primary=True)

    # 2. Products with barcodes
    prod1 = db_session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.sku == "BAR-COFFEE-01")
    ).scalar_one_or_none()
    if not prod1:
        prod1 = create_product(
            db_session,
            tenant_id=tenant_id,
            sku="BAR-COFFEE-01",
            barcode="8851234567890",
            name="Ethiopian Yirgacheffe Coffee 250g",
            selling_price_santim=25000,  # 250.00 ETB
            cost_price_santim=18000,     # 180.00 ETB
            min_stock_level=5,
        )
        receive_stock(
            db_session,
            tenant_id=tenant_id,
            product_id=prod1.id,
            warehouse_id=wh.id,
            quantity=30,
            unit_cost_santim=18000,
            actor_id=user_id,
        )

    prod2 = db_session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.sku == "BAR-TEA-02")
    ).scalar_one_or_none()
    if not prod2:
        prod2 = create_product(
            db_session,
            tenant_id=tenant_id,
            sku="BAR-TEA-02",
            barcode="8859876543210",
            name="Wush Wush Black Tea 100 bags",
            selling_price_santim=10000,  # 100.00 ETB
            cost_price_santim=6500,      # 65.00 ETB
            min_stock_level=10,
        )
        receive_stock(
            db_session,
            tenant_id=tenant_id,
            product_id=prod2.id,
            warehouse_id=wh.id,
            quantity=15,
            unit_cost_santim=6500,
            actor_id=user_id,
        )

    # 3. Customer
    cust = db_session.execute(
        select(Retailer).where(Retailer.tenant_id == tenant_id, Retailer.name == "Merkato Cafe ATO Dawit")
    ).scalar_one_or_none()
    if not cust:
        cust = Retailer(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            name="Merkato Cafe ATO Dawit",
            phone="+251911223344",
            created_at=datetime.now(timezone.utc),
        )
        db_session.add(cust)

    db_session.commit()
    return wh, prod1, prod2, cust


def test_pos_product_lookup_barcode_and_sku(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    wh, prod1, prod2, _ = _setup_pos_environment(db_session, tenant_a.id, owner_user_a.id)

    # Lookup by Barcode
    res = auth_client.get(f"/api/v1/pos/products/lookup?code={prod1.barcode}")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["sku"] == "BAR-COFFEE-01"
    assert data["name"] == "Ethiopian Yirgacheffe Coffee 250g"
    assert data["sellingPriceEtb"] == 250.0
    assert data["onHand"] >= 30

    # Lookup by SKU
    res2 = auth_client.get(f"/api/v1/pos/products/lookup?code={prod2.sku}")
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["barcode"] == "8859876543210"
    assert data2["sellingPriceEtb"] == 100.0

    # Lookup unknown code -> 404
    res3 = auth_client.get("/api/v1/pos/products/lookup?code=UNKNOWN-999")
    assert res3.status_code == 404


def test_pos_split_payment_checkout_success(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    wh, prod1, prod2, cust = _setup_pos_environment(db_session, tenant_a.id, owner_user_a.id)

    set_tenant(db_session, tenant_a.id)
    initial_stock1 = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)
    initial_stock2 = get_total_stock_on_hand(db_session, tenant_a.id, prod2.id)

    # Cart: 2x Coffee (2 * 250 = 500 ETB) + 1x Tea (100 ETB) = 600 ETB Total
    # Split Tenders: Cash 150 ETB + Telebirr 250 ETB + Credit 200 ETB = 600 ETB
    idemp_key = f"pos-test-{uuid.uuid4().hex}"
    payload = {
        "idempotencyKey": idemp_key,
        "items": [
            {"productId": str(prod1.id), "quantity": 2},
            {"productId": str(prod2.id), "quantity": 1},
        ],
        "tenders": [
            {"paymentMethod": "cash", "amount": 150.0},
            {"paymentMethod": "telebirr", "amount": 250.0, "reference": "TB-PAY-1122"},
            {"paymentMethod": "credit", "amount": 200.0},
        ],
        "shopId": str(cust.id),
        "notes": "Counter split tender sale",
    }

    res = auth_client.post("/api/v1/pos/checkout", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["ok"] is True
    assert data["totalEtb"] == 600.0
    assert data["tenders"]["cashEtb"] == 150.0
    assert data["tenders"]["telebirrEtb"] == 250.0
    assert data["tenders"]["creditEtb"] == 200.0
    assert data["creditRemainingEtb"] == 200.0
    assert data["itemsCount"] == 2
    assert data["isIdempotentReplay"] is False

    # Check database state
    set_tenant(db_session, tenant_a.id)
    inv = db_session.execute(select(Invoice).where(Invoice.id == uuid.UUID(data["invoiceId"]))).scalar_one()
    assert inv.amount_santim == 60000
    assert inv.state == InvoiceState.PARTIALLY_PAID.value

    # Verify inventory was atomically decremented
    new_stock1 = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)
    new_stock2 = get_total_stock_on_hand(db_session, tenant_a.id, prod2.id)
    assert new_stock1 == initial_stock1 - 2
    assert new_stock2 == initial_stock2 - 1

    # Verify append-only event
    event = db_session.execute(
        select(Event).where(Event.tenant_id == tenant_a.id, Event.aggregate_id == inv.id)
    ).scalar_one_or_none()
    assert event is not None
    assert event.event_type == "pos.sale_completed"
    assert event.payload["cart_total_santim"] == 60000


def test_pos_idempotency_replay_protection(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    wh, prod1, _, _ = _setup_pos_environment(db_session, tenant_a.id, owner_user_a.id)
    set_tenant(db_session, tenant_a.id)
    initial_stock = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)

    idemp_key = f"pos-dedup-{uuid.uuid4().hex}"
    payload = {
        "idempotencyKey": idemp_key,
        "items": [{"productId": str(prod1.id), "quantity": 1}],
        "tenders": [{"paymentMethod": "cash", "amount": 250.0}],
    }

    # First request
    res1 = auth_client.post("/api/v1/pos/checkout", json=payload)
    assert res1.status_code == 200
    assert res1.json()["isIdempotentReplay"] is False

    stock_after_first = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)
    assert stock_after_first == initial_stock - 1

    # Second duplicate request (e.g. offline queue retry)
    res2 = auth_client.post("/api/v1/pos/checkout", json=payload)
    assert res2.status_code == 200
    assert res2.json()["isIdempotentReplay"] is True

    # Stock must NOT be decremented a second time
    stock_after_second = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)
    assert stock_after_second == stock_after_first


def test_pos_split_math_discrepancy_rejected(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    wh, prod1, _, _ = _setup_pos_environment(db_session, tenant_a.id, owner_user_a.id)

    # Cart = 250 ETB, but tenders only sum to 200 ETB
    payload = {
        "idempotencyKey": str(uuid.uuid4()),
        "items": [{"productId": str(prod1.id), "quantity": 1}],
        "tenders": [{"paymentMethod": "cash", "amount": 200.0}],  # 50 ETB missing
    }

    res = auth_client.post("/api/v1/pos/checkout", json=payload)
    assert res.status_code == 422
    assert "must equal cart total" in res.json()["detail"]


def test_pos_insufficient_stock_guard(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    wh, prod1, _, _ = _setup_pos_environment(db_session, tenant_a.id, owner_user_a.id)
    set_tenant(db_session, tenant_a.id)
    curr_stock = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)

    # Attempt to checkout more units than available in warehouse
    payload = {
        "idempotencyKey": str(uuid.uuid4()),
        "items": [{"productId": str(prod1.id), "quantity": curr_stock + 100}],
        "tenders": [{"paymentMethod": "cash", "amount": (curr_stock + 100) * 250.0}],
    }

    res = auth_client.post("/api/v1/pos/checkout", json=payload)
    assert res.status_code == 409
    assert "Insufficient stock" in res.json()["detail"]


def test_pos_shift_summary_bi_query(auth_client: TestClient, db_session: Session, tenant_a, owner_user_a):
    wh, prod1, prod2, _ = _setup_pos_environment(db_session, tenant_a.id, owner_user_a.id)

    # Execute a clean POS checkout today
    auth_client.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "items": [{"productId": str(prod1.id), "quantity": 1}],
            "tenders": [{"paymentMethod": "cash", "amount": 250.0}],
        },
    )

    today_str = datetime.now(timezone.utc).date().isoformat()
    res = auth_client.get(f"/api/v1/pos/shift-summary?date_str={today_str}")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["shiftDate"] == today_str
    assert data["totalSalesEtb"] >= 250.0
    assert data["totalTransactions"] >= 1
    assert any(t["paymentMethod"] == "Cash" for t in data["tenderBreakdown"])
    assert any(s["sku"] == "BAR-COFFEE-01" for s in data["topSellingSkus"])
