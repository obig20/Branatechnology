"""
tests/api/test_pillar_alignment.py

End-to-end API & domain tests for:
  1. Split-payment POS checkout with Telebirr/CBE/BOA + duplicate-reference 409 blocking.
  2. Offline-queued digital checkout & credit repayment (pendingVerification -> L4 -> L2 sync).
  3. Unified SKU-level profitability, sales velocity, and dead-stock flags in integer santim.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, receive_stock
from app.kernel.enums import EvidenceLevel
from app.kernel.models import Event, PaymentLine, Retailer, User
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture(autouse=True)
def enable_inventory(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)


@pytest.fixture
def auth_client(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


def _seed_shop_items(db_session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID):
    set_tenant(db_session, tenant_id)
    wh = create_warehouse(db_session, tenant_id=tenant_id, code=f"WH-{uuid.uuid4().hex[:4]}", name="Main", is_primary=True)

    fast_prod = create_product(
        db_session,
        tenant_id=tenant_id,
        sku=f"SKU-FAST-{uuid.uuid4().hex[:4]}",
        barcode="8850001112223",
        name="Fast Sugar 1kg",
        selling_price_santim=15000,  # 150.00 ETB
        cost_price_santim=10000,     # 100.00 ETB (50 ETB profit, 33.33% margin)
        min_stock_level=5,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_id,
        product_id=fast_prod.id,
        warehouse_id=wh.id,
        quantity=20,
        unit_cost_santim=10000,
        actor_id=user_id,
    )

    dead_prod = create_product(
        db_session,
        tenant_id=tenant_id,
        sku=f"SKU-DEAD-{uuid.uuid4().hex[:4]}",
        barcode="8850009998887",
        name="Slow Spice Jar",
        selling_price_santim=20000,
        cost_price_santim=12000,
        min_stock_level=2,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_id,
        product_id=dead_prod.id,
        warehouse_id=wh.id,
        quantity=10,
        unit_cost_santim=12000,
        actor_id=user_id,
    )

    customer = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name="Selam Retail Shop",
        phone="+251911334455",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(customer)
    db_session.commit()
    return wh, fast_prod, dead_prod, customer


def test_pos_boa_qr_checkout_and_duplicate_rejection_across_pos_and_repayment(
    auth_client: TestClient,
    db_session: Session,
    tenant_a,
    owner_user_a: User,
):
    wh, fast_prod, _dead_prod, customer = _seed_shop_items(db_session, tenant_a.id, owner_user_a.id)

    # 1. Offline-queued POS split checkout with BOA QR URL + Credit
    boa_qr = "https://cs.bankofabyssinia.com/slip/?trx=FT26333BOA77"
    r1 = auth_client.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": f"pos-boa-{uuid.uuid4().hex}",
            "warehouseId": str(wh.id),
            "shopId": str(customer.id),
            "items": [{"productId": str(fast_prod.id), "quantity": 4}],  # 600 ETB
            "tenders": [
                {"paymentMethod": "boa", "amount": 400.0, "reference": boa_qr, "pendingVerification": True},
                {"paymentMethod": "credit", "amount": 200.0},
            ],
        },
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["tenders"]["boaEtb"] == 400.0
    assert d1["tenders"]["creditEtb"] == 200.0
    assert len(d1["paymentLines"]) == 1
    assert d1["paymentLines"][0]["reference"] == "FT26333BOA77"
    assert d1["paymentLines"][0]["evidenceLevel"] == EvidenceLevel.L4.value
    pl_id = d1["paymentLines"][0]["paymentLineId"]

    # 2. Duplicate reuse of the same reference on another POS checkout is blocked with 409
    r_dup_pos = auth_client.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": f"pos-dup-{uuid.uuid4().hex}",
            "warehouseId": str(wh.id),
            "items": [{"productId": str(fast_prod.id), "quantity": 1}],
            "tenders": [{"paymentMethod": "boa", "amount": 150.0, "reference": "FT26333BOA77"}],
        },
    )
    assert r_dup_pos.status_code == 409, r_dup_pos.text

    # 3. Duplicate reuse on a credit repayment is also blocked with 409
    r_dup_repay = auth_client.post(
        "/api/v1/credits/repayments",
        json={
            "shopId": str(customer.id),
            "amount": 100.0,
            "paymentMethod": "boa",
            "idempotencyKey": f"repay-dup-{uuid.uuid4().hex}",
            "reference": "FT26333BOA77",
        },
    )
    assert r_dup_repay.status_code == 409, r_dup_repay.text

    # 4. Offline sync follow-up verification promotes the L4 line using SMS slip -> L2
    r_verify = auth_client.post(
        "/api/v1/payments/verify-digital",
        json={
            "paymentLineId": pl_id,
            "receiptTextOrReference": "Dear Customer, Bank of Abyssinia credited ETB 400.00. Ref: FT26333BOA77.",
            "expectedAmountEtb": 400.0,
        },
    )
    assert r_verify.status_code == 200, r_verify.text
    assert r_verify.json()["evidenceLevel"] == "L2"

    # 5. Verify Daily Close preview counts BOA under expectedBoaEtb (NOT cash!)
    r_dc = auth_client.get("/api/v1/daily-close/preview")
    assert r_dc.status_code == 200, r_dc.text
    assert r_dc.json()["expectedBoaEtb"] >= 400.0

    # Confirm duplicate event was recorded
    set_tenant(db_session, tenant_a.id)
    dup_events = db_session.execute(
        select(Event).where(Event.tenant_id == tenant_a.id, Event.event_type == "payment.duplicate_flagged")
    ).scalars().all()
    assert len(dup_events) >= 2


def test_unified_sku_analytics_and_dead_stock_flags(
    auth_client: TestClient,
    db_session: Session,
    tenant_a,
    owner_user_a: User,
):
    wh, fast_prod, dead_prod, _ = _seed_shop_items(db_session, tenant_a.id, owner_user_a.id)

    # Sell 3 units of fast_prod (revenue 45,000 santim, cost 30,000 santim -> 15,000 santim GP)
    res_sale = auth_client.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": f"sku-sale-{uuid.uuid4().hex}",
            "warehouseId": str(wh.id),
            "items": [{"productId": str(fast_prod.id), "quantity": 3}],
            "tenders": [{"paymentMethod": "cash", "amount": 450.0}],
        },
    )
    assert res_sale.status_code == 200, res_sale.text

    res_sku = auth_client.get("/api/v1/inventory/sku-analytics?days=30")
    assert res_sku.status_code == 200, res_sku.text
    body = res_sku.json()
    by_id = {row["product_id"]: row for row in body["skus"]}

    fast_row = by_id[str(fast_prod.id)]
    assert fast_row["units_sold"] == 3
    assert fast_row["revenue_santim"] == 45000
    assert fast_row["cogs_santim"] == 30000
    assert fast_row["gross_profit_santim"] == 15000
    assert fast_row["gross_margin_percentage"] == 33.33
    assert fast_row["is_dead_stock"] is False

    dead_row = by_id[str(dead_prod.id)]
    assert dead_row["units_sold"] == 0
    assert dead_row["is_dead_stock"] is True
    assert dead_row["trapped_capital_santim"] == 120000  # 10 * 12,000 santim
    assert dead_row["velocity_status"] == "DEAD_STOCK"
    assert body["summary"]["dead_stock_count"] >= 1
    assert body["summary"]["total_trapped_capital_santim"] >= 120000
