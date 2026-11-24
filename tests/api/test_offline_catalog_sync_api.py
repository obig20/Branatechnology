"""
tests/api/test_offline_catalog_sync_api.py

Integration tests for POS Offline Catalog Sync and Multi-Endpoint Idempotent Replay Safety.

Enforces:
  - Rule 1: Integer Santim BigInteger calculations.
  - Rule 3 & 8: PostgreSQL Multi-Tenant RLS isolation.
  - Offline Catalog Sync: Delta & full sync of products, stock on hand, and customer credit balances.
  - Idempotent Replay Safety: Zero 500 errors on duplicate client re-transmissions.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, receive_stock
from app.kernel.models import Product, Retailer, Tenant, User, Warehouse
from app.kernel.sales import record_credit_sale
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture
def auth_client_owner(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


@pytest.fixture
def auth_client_tenant_b(client: TestClient, db_session: Session, owner_user_b: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_b)
    return client


def _setup_catalog_data(db_session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID):
    set_tenant(db_session, tenant_id)

    wh = db_session.execute(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.code == "WH-SYNC")
    ).scalar_one_or_none()
    if not wh:
        wh = create_warehouse(db_session, tenant_id=tenant_id, code="WH-SYNC", name="Sync Test Depot", is_primary=True)

    prod1 = create_product(
        db_session,
        tenant_id=tenant_id,
        sku="SYNC-COFFEE-01",
        barcode="600123456789",
        name="Harar Coffee 500g",
        selling_price_santim=42000,  # 420.00 ETB
        cost_price_santim=31000,
        min_stock_level=10,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_id,
        product_id=prod1.id,
        warehouse_id=wh.id,
        quantity=50,
        unit_cost_santim=31000,
    )

    prod2 = create_product(
        db_session,
        tenant_id=tenant_id,
        sku="SYNC-TEA-02",
        barcode="600987654321",
        name="Wushwush Black Tea 100 bags",
        selling_price_santim=15000,  # 150.00 ETB
        cost_price_santim=9500,
        min_stock_level=5,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_id,
        product_id=prod2.id,
        warehouse_id=wh.id,
        quantity=30,
        unit_cost_santim=9500,
    )

    # Customer with credit sale
    retailer = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name="Merkato Sync Mart",
        phone="+251911998877",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(retailer)
    db_session.flush()

    today = datetime.now(timezone.utc).date()
    record_credit_sale(
        db_session,
        tenant_id=tenant_id,
        user_id=user_id,
        invoice_number=f"INV-SYNC-{uuid.uuid4().hex[:4].upper()}",
        retailer_id=retailer.id,
        amount_santim=84000,  # 840.00 ETB
        issued_date=today,
        due_date=today + timedelta(days=7),
    )
    db_session.commit()
    return prod1, prod2, retailer


def test_catalog_sync_full_and_delta(
    auth_client_owner: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
):
    """
    Verify full catalog sync returns all active products with barcodes,
    stock on hand, santim prices, and customer credit balances.
    Verify delta sync filters by updated_since.
    """
    prod1, prod2, retailer = _setup_catalog_data(db_session, tenant_a.id, owner_user_a.id)

    # 1. Full sync
    resp = auth_client_owner.get("/api/v1/pos/catalog-sync")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert "serverTime" in data
    server_time = data["serverTime"]

    products = {p["sku"]: p for p in data["products"]}
    assert "SYNC-COFFEE-01" in products
    assert products["SYNC-COFFEE-01"]["barcode"] == "600123456789"
    assert products["SYNC-COFFEE-01"]["retailPriceSantim"] == 42000
    assert products["SYNC-COFFEE-01"]["retailPriceEtb"] == 420.0
    assert products["SYNC-COFFEE-01"]["quantityOnHand"] == 50

    customers = {c["id"]: c for c in data["customers"]}
    assert str(retailer.id) in customers
    assert customers[str(retailer.id)]["openBalanceSantim"] == 84000
    assert customers[str(retailer.id)]["openBalanceEtb"] == 840.0

    # 2. Delta sync with future cursor -> no products returned
    future_cursor = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    resp_delta = auth_client_owner.get(f"/api/v1/pos/catalog-sync?updated_since={future_cursor}")
    assert resp_delta.status_code == 200
    delta_data = resp_delta.json()
    assert len(delta_data["products"]) == 0

    # 3. Delta sync with past cursor -> returns items
    past_cursor = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    resp_delta_past = auth_client_owner.get(f"/api/v1/pos/catalog-sync?updated_since={past_cursor}")
    assert resp_delta_past.status_code == 200
    assert len(resp_delta_past.json()["products"]) >= 2


def test_catalog_sync_tenant_rls_isolation(
    auth_client_owner: TestClient,
    auth_client_tenant_b: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    tenant_b: Tenant,
    owner_user_a: User,
):
    """
    Ensure Tenant B cannot see Tenant A's products or customer balances.
    """
    prod1, prod2, retailer = _setup_catalog_data(db_session, tenant_a.id, owner_user_a.id)

    # Tenant B requests catalog sync
    resp_b = auth_client_tenant_b.get("/api/v1/pos/catalog-sync")
    assert resp_b.status_code == 200
    data_b = resp_b.json()

    b_skus = [p["sku"] for p in data_b["products"]]
    assert "SYNC-COFFEE-01" not in b_skus
    assert "SYNC-TEA-02" not in b_skus

    b_cust_ids = [c["id"] for c in data_b["customers"]]
    assert str(retailer.id) not in b_cust_ids


def test_multi_endpoint_idempotent_replay_safety(
    auth_client_owner: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
):
    """
    Verify write endpoints never return 500 Server Error when replaying
    identical offline requests across interrupted connections.
    """
    prod1, prod2, retailer = _setup_catalog_data(db_session, tenant_a.id, owner_user_a.id)

    # 1. POS Checkout Replay
    idemp_pos = f"offline-pos-{uuid.uuid4().hex}"
    pos_payload = {
        "idempotencyKey": idemp_pos,
        "items": [{"productId": str(prod1.id), "quantity": 1}],
        "tenders": [{"paymentMethod": "cash", "amount": 420.0}],
    }
    r_pos1 = auth_client_owner.post("/api/v1/pos/checkout", json=pos_payload)
    assert r_pos1.status_code == 200, r_pos1.text
    r_pos2 = auth_client_owner.post("/api/v1/pos/checkout", json=pos_payload)
    # Replay returns 200 with existing invoice result
    assert r_pos2.status_code == 200
    assert r_pos2.json()["invoiceId"] == r_pos1.json()["invoiceId"]

    # 2. Credit Repayment Replay
    idemp_repay = f"offline-repay-{uuid.uuid4().hex}"
    repay_payload = {
        "shopId": str(retailer.id),
        "amount": 100.0,
        "paymentMethod": "cash",
        "idempotencyKey": idemp_repay,
    }
    r_rep1 = auth_client_owner.post("/api/v1/credits/repayments", json=repay_payload)
    assert r_rep1.status_code == 200, r_rep1.text
    r_rep2 = auth_client_owner.post("/api/v1/credits/repayments", json=repay_payload)
    # Replay returns 409 Conflict (idempotency caught, never 500)
    assert r_rep2.status_code == 409
    assert "already processed" in r_rep2.json()["detail"]

    # 3. Digital Payment Verification Replay
    ref_code = f"TB-OFFLINE-{uuid.uuid4().hex[:6].upper()}"
    verify_payload = {
        "receiptTextOrReference": f"You have received ETB 200.00. Transaction number: {ref_code}.",
    }
    r_v1 = auth_client_owner.post("/api/v1/payments/verify-digital", json=verify_payload)
    assert r_v1.status_code == 200, r_v1.text
    r_v2 = auth_client_owner.post("/api/v1/payments/verify-digital", json=verify_payload)
    assert r_v2.status_code == 409
    assert "already been verified" in r_v2.json()["detail"]
