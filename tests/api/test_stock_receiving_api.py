"""
tests/api/test_stock_receiving_api.py

Integration tests for Module 006: Stock Receiving, Supplier Purchase Orders & True Gross Margin BI.
Enforces:
  - Rule 1: Integer Santim BigInteger calculations for landed unit costs, WAC, COGS, and payables.
  - Rule 2: Evidence Ladder (L2 digital transfer reference, L3 cash drawer).
  - Rule 3 & 8: Forced PostgreSQL Multi-Tenant RLS isolation.
  - Rule 4: Append-only audit events (inventory.stock_received) & immutable StockMovement(receipt).
  - Rule 6: Read-only BI Margin Health & Daily Close COGS / Margin Compression / Near-Expiry alerts.
  - Rule 7: RBAC enforcement (Storekeepers/Warehouse Managers/Managers/Owners allowed; Cashiers 403).
  - Idempotency: Duplicate idempotencyKey returns replay result without double-incrementing stock.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import (
    create_product,
    create_warehouse,
    get_total_stock_on_hand,
    receive_stock,
)
from app.kernel.enums import StockMovementType
from app.kernel.models import (
    Event,
    Product,
    ProductBatch,
    PurchaseOrder,
    StockMovement,
    Tenant,
    User,
    Warehouse,
)
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


def _now() -> datetime:
    return datetime.now(timezone.utc)


@pytest.fixture
def storekeeper_user_a(db_session: Session, tenant_a: Tenant) -> User:
    set_tenant(db_session, tenant_a.id)
    u = User(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        role="storekeeper",
        display_name="Alpha Storekeeper",
        email=f"storekeeper_{uuid.uuid4().hex[:6]}@alpha.et",
        phone=f"+251911{uuid.uuid4().hex[:6]}",
        created_at=_now(),
    )
    db_session.add(u)
    db_session.flush()
    return u


@pytest.fixture
def warehouse_manager_a(db_session: Session, tenant_a: Tenant) -> User:
    set_tenant(db_session, tenant_a.id)
    u = User(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        role="warehouse_manager",
        display_name="Alpha Warehouse Manager",
        email=f"whmgr_{uuid.uuid4().hex[:6]}@alpha.et",
        phone=f"+251922{uuid.uuid4().hex[:6]}",
        created_at=_now(),
    )
    db_session.add(u)
    db_session.flush()
    return u


def _setup_inventory_env(db_session: Session, tenant_id: uuid.UUID, actor_id: uuid.UUID):
    set_tenant(db_session, tenant_id)
    wh = create_warehouse(
        db_session,
        tenant_id=tenant_id,
        code=f"WH-{uuid.uuid4().hex[:4].upper()}",
        name="Merkato Storeroom",
        is_primary=True,
    )
    prod1 = create_product(
        db_session,
        tenant_id=tenant_id,
        sku=f"OIL-{uuid.uuid4().hex[:4].upper()}",
        barcode="600111222333",
        name="Sunflower Cooking Oil 5L",
        selling_price_santim=20000,  # 200.00 ETB
        cost_price_santim=10000,     # 100.00 ETB
        base_uom="bottle",
        min_stock_level=5,
        max_stock_level=50,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_id,
        product_id=prod1.id,
        warehouse_id=wh.id,
        quantity=10,
        unit_cost_santim=10000,
        actor_id=actor_id,
        reason="Opening seed stock",
    )

    prod2 = create_product(
        db_session,
        tenant_id=tenant_id,
        sku=f"MILK-{uuid.uuid4().hex[:4].upper()}",
        barcode="600444555666",
        name="UHT Dairy Carton",
        selling_price_santim=8500,  # 85.00 ETB
        cost_price_santim=0,
        base_uom="carton",
        min_stock_level=10,
        max_stock_level=40,
    )
    db_session.commit()
    return wh, prod1, prod2


def test_supplier_crud_and_cashier_rbac(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    cashier_user_a: User,
    storekeeper_user_a: User,
):
    # 1. Cashier cannot create suppliers (403)
    authenticate_client(client, db_session, cashier_user_a)
    res_cashier = client.post(
        "/api/v1/inventory/suppliers",
        json={"name": "Unauthorized Supplier", "phone": "+251911000099"},
    )
    assert res_cashier.status_code == 403

    # 2. Storekeeper creates supplier (201)
    authenticate_client(client, db_session, storekeeper_user_a)
    res_create = client.post(
        "/api/v1/inventory/suppliers",
        json={
            "name": "Adama Millers PLC",
            "phone": "+251911778899",
            "tin_number": "0011223344",
            "lead_time_days": 4,
            "payment_terms_days": 14,
        },
    )
    assert res_create.status_code == 201, res_create.text
    sup = res_create.json()
    assert sup["name"] == "Adama Millers PLC"

    # 3. Duplicate supplier name returns 409 Conflict
    res_dup = client.post(
        "/api/v1/inventory/suppliers",
        json={"name": "Adama Millers PLC"},
    )
    assert res_dup.status_code == 409

    # 4. List suppliers returns created supplier
    res_list = client.get("/api/v1/inventory/suppliers")
    assert res_list.status_code == 200
    assert any(s["id"] == sup["id"] for s in res_list.json()["suppliers"])


def test_atomic_multi_line_receive_batch_wac_and_l2_transfer(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    storekeeper_user_a: User,
):
    wh, prod1, prod2 = _setup_inventory_env(db_session, tenant_a.id, storekeeper_user_a.id)
    authenticate_client(client, db_session, storekeeper_user_a)

    sup_res = client.post(
        "/api/v1/inventory/suppliers",
        json={"name": "Ethio Import Supply", "payment_terms_days": 15},
    )
    assert sup_res.status_code == 201
    sup_id = sup_res.json()["id"]

    exp_date = (date.today() + timedelta(days=120)).isoformat()

    # Negative test: paid_transfer without L2 paymentReference -> 422 & no partial mutation
    bad_res = client.post(
        "/api/v1/inventory/receive-batch",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "warehouseId": str(wh.id),
            "supplierId": sup_id,
            "paymentStatus": "paid_transfer",
            "items": [{"productId": str(prod1.id), "quantity": 5, "unitCostEtb": 120.0}],
        },
    )
    assert bad_res.status_code == 422

    # Valid multi-line delivery with batch + expiry + paid_transfer (L2)
    # prod1: existing 10 @ 100.00 ETB + new 10 @ 120.00 ETB -> exact WAC = 110.00 ETB (11000 santim)
    # prod2: existing 0 @ 0 + new 25 @ 45.50 ETB (4550 santim) + expiryDate
    idemp_key = str(uuid.uuid4())
    res = client.post(
        "/api/v1/inventory/receive-batch",
        json={
            "idempotencyKey": idemp_key,
            "warehouseId": str(wh.id),
            "supplierId": sup_id,
            "paymentStatus": "paid_transfer",
            "paymentReference": "FT-20261125-8899",
            "supplierInvoiceNumber": "SUP-INV-441",
            "items": [
                {
                    "productId": str(prod1.id),
                    "quantity": 10,
                    "unitCostEtb": 120.00,
                    "batchNumber": "OIL-B-01",
                },
                {
                    "productId": str(prod2.id),
                    "quantity": 25,
                    "unitCostEtb": 45.50,
                    "expiryDate": exp_date,
                },
            ],
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["ok"] is True
    assert data["isIdempotentReplay"] is False
    assert data["evidenceLevel"] == "L2"
    assert data["paymentReference"] == "FT-20261125-8899"
    # Total cost = (10 * 12000) + (25 * 4550) = 120000 + 113750 = 233750 santim (2337.50 ETB)
    assert data["totalCostSantim"] == 233750
    assert data["totalCostEtb"] == 2337.5
    assert data["supplierPayableSantim"] == 0
    assert data["itemsCount"] == 2
    assert data["purchaseOrderId"] is not None

    line1, line2 = data["items"][0], data["items"][1]
    assert line1["newCostSantim"] == 11000
    assert line1["newOnHand"] == 20
    assert line1["batchNumber"] == "OIL-B-01"
    assert line2["unitCostSantim"] == 4550
    assert line2["newCostSantim"] == 4550
    assert line2["newOnHand"] == 25
    assert line2["expiryDate"] == exp_date

    # Verify DB state: integer santim unit costs, batches, PurchaseOrder, StockMovement, Event
    set_tenant(db_session, tenant_a.id)
    db_session.expire_all()
    p1_db = db_session.get(Product, prod1.id)
    p2_db = db_session.get(Product, prod2.id)
    assert p1_db is not None and p1_db.cost_price_santim == 11000
    assert p2_db is not None and p2_db.cost_price_santim == 4550
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod1.id) == 20
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod2.id) == 25

    batches_p2 = db_session.execute(
        select(ProductBatch).where(ProductBatch.tenant_id == tenant_a.id, ProductBatch.product_id == prod2.id)
    ).scalars().all()
    assert len(batches_p2) == 1
    assert batches_p2[0].expiry_date == date.fromisoformat(exp_date)

    po = db_session.get(PurchaseOrder, uuid.UUID(data["purchaseOrderId"]))
    assert po is not None
    assert po.status == "received"
    assert po.total_amount_santim == 233750

    ev = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "inventory.stock_received",
        )
    ).scalar_one()
    assert ev.evidence_level == "L2"
    assert ev.payload["total_cost_santim"] == 233750


def test_supplier_credit_payable_and_idempotency_replay(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    warehouse_manager_a: User,
):
    wh, prod1, _ = _setup_inventory_env(db_session, tenant_a.id, warehouse_manager_a.id)
    authenticate_client(client, db_session, warehouse_manager_a)

    sup_res = client.post(
        "/api/v1/inventory/suppliers",
        json={"name": "Wonji Sugar Credit Supplier", "payment_terms_days": 30},
    )
    assert sup_res.status_code == 201
    sup_id = sup_res.json()["id"]

    idemp_key = str(uuid.uuid4())
    payload = {
        "idempotencyKey": idemp_key,
        "warehouseId": str(wh.id),
        "supplierId": sup_id,
        "paymentStatus": "supplier_credit",
        "items": [{"productId": str(prod1.id), "quantity": 10, "unitCostSantim": 14000}],
    }

    # 1st submission
    r1 = client.post("/api/v1/inventory/receive-batch", json=payload)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["isIdempotentReplay"] is False
    assert d1["paymentStatus"] == "supplier_credit"
    assert d1["supplierPayableSantim"] == 140000  # 10 * 140.00 ETB

    # Verify supplier list reflects tracked payable
    sup_list = client.get("/api/v1/inventory/suppliers").json()["suppliers"]
    matched_sup = next(s for s in sup_list if s["id"] == sup_id)
    assert matched_sup["outstanding_payable_santim"] == 140000
    assert matched_sup["outstanding_payable_etb"] == 1400.0

    set_tenant(db_session, tenant_a.id)
    stock_after_first = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)
    assert stock_after_first == 20  # 10 opening + 10 received

    # 2nd duplicate offline replay
    r2 = client.post("/api/v1/inventory/receive-batch", json=payload)
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["isIdempotentReplay"] is True
    assert d2["receiptId"] == d1["receiptId"]

    # Stock MUST NOT double-increment and payable MUST NOT double-count
    set_tenant(db_session, tenant_a.id)
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod1.id) == 20
    sup_list_2 = client.get("/api/v1/inventory/suppliers").json()["suppliers"]
    matched_sup_2 = next(s for s in sup_list_2 if s["id"] == sup_id)
    assert matched_sup_2["outstanding_payable_santim"] == 140000


def test_cashier_forbidden_from_receiving_stock(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
    cashier_user_a: User,
):
    wh, prod1, _ = _setup_inventory_env(db_session, tenant_a.id, owner_user_a.id)
    set_tenant(db_session, tenant_a.id)
    before_qty = get_total_stock_on_hand(db_session, tenant_a.id, prod1.id)
    before_cost = prod1.cost_price_santim

    authenticate_client(client, db_session, cashier_user_a)
    res = client.post(
        "/api/v1/inventory/receive-batch",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "warehouseId": str(wh.id),
            "paymentStatus": "paid_cash",
            "items": [{"productId": str(prod1.id), "quantity": 5, "unitCostEtb": 150.0}],
        },
    )
    assert res.status_code == 403
    assert "cashier" in res.json()["detail"].lower()

    set_tenant(db_session, tenant_a.id)
    db_session.expire_all()
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod1.id) == before_qty
    assert db_session.get(Product, prod1.id).cost_price_santim == before_cost


def test_stock_receiving_multi_tenant_rls_isolation(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    tenant_b: Tenant,
    owner_user_a: User,
    owner_user_b: User,
):
    wh_a, prod1_a, _ = _setup_inventory_env(db_session, tenant_a.id, owner_user_a.id)

    # Tenant B sets up its own warehouse
    set_tenant(db_session, tenant_b.id)
    wh_b = create_warehouse(db_session, tenant_id=tenant_b.id, code="WH-B", name="Beta Depot", is_primary=True)
    db_session.commit()

    # Tenant A creates supplier
    authenticate_client(client, db_session, owner_user_a)
    sup_a = client.post("/api/v1/inventory/suppliers", json={"name": "Alpha Private Supplier"}).json()

    # Tenant B tries to receive against Tenant A's product -> 404 Not Found
    authenticate_client(client, db_session, owner_user_b)
    r_cross_prod = client.post(
        "/api/v1/inventory/receive-batch",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "warehouseId": str(wh_b.id),
            "paymentStatus": "paid_cash",
            "items": [{"productId": str(prod1_a.id), "quantity": 2, "unitCostEtb": 100.0}],
        },
    )
    assert r_cross_prod.status_code == 404

    # Tenant B queries suppliers -> sees 0 Tenant A suppliers
    sup_b_list = client.get("/api/v1/inventory/suppliers").json()["suppliers"]
    assert all(s["id"] != sup_a["id"] for s in sup_b_list)


def test_margin_compression_expiry_overstock_and_daily_close_briefing_bi(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
):
    wh, prod_oil, prod_milk = _setup_inventory_env(db_session, tenant_a.id, owner_user_a.id)
    authenticate_client(client, db_session, owner_user_a)

    # 1. Restock prod_oil at steep cost inflation using costingMethod='latest' so cost becomes 190.00 ETB vs retail 200.00 ETB (5% margin -> triggers compression alert < 10%)
    #    And receive 60 cartons of prod_milk (max_stock_level=40 -> OVERSTOCKED) expiring in 10 days (-> NEAR_EXPIRY)
    soon_expiry = (date.today() + timedelta(days=10)).isoformat()
    rec_res = client.post(
        "/api/v1/inventory/receive-batch",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "warehouseId": str(wh.id),
            "paymentStatus": "paid_cash",
            "costingMethod": "latest",
            "items": [
                {"productId": str(prod_oil.id), "quantity": 10, "unitCostEtb": 190.00},
                {
                    "productId": str(prod_milk.id),
                    "quantity": 60,
                    "unitCostEtb": 50.00,
                    "batchNumber": "MILK-EXP-10D",
                    "expiryDate": soon_expiry,
                },
            ],
        },
    )
    assert rec_res.status_code == 200, rec_res.text
    rec_data = rec_res.json()
    assert len(rec_data["marginAlertsTriggered"]) == 1
    assert rec_data["marginAlertsTriggered"][0]["sku"] == prod_oil.sku
    assert rec_data["marginAlertsTriggered"][0]["marginPct"] == 5.0

    # 2. Execute a POS checkout today (selling 2x prod_oil @ 200 ETB = 400 ETB rev, COGS = 2 * 190 = 380 ETB, GP = 20 ETB -> 5% margin)
    pos_res = client.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "items": [{"productId": str(prod_oil.id), "quantity": 2}],
            "tenders": [{"paymentMethod": "cash", "amount": 400.0}],
        },
    )
    assert pos_res.status_code == 200, pos_res.text

    # 3. Query read-only GET /api/v1/inventory/margin-health
    mh_res = client.get("/api/v1/inventory/margin-health")
    assert mh_res.status_code == 200, mh_res.text
    mh = mh_res.json()

    assert mh["periodRevenueSantim"] == 40000
    assert mh["periodCogsSantim"] == 38000
    assert mh["periodGrossProfitSantim"] == 2000
    assert mh["periodGrossMarginPercentage"] == 5.0

    assert any(a["sku"] == prod_oil.sku and a["marginPct"] == 5.0 for a in mh["marginCompressionAlerts"])
    oil_alert = next(a for a in mh["marginCompressionAlerts"] if a["sku"] == prod_oil.sku)
    assert oil_alert["recommendedSellingPriceEtb"] > 200.0
    assert "Adjust retail price" in oil_alert["recommendedAction"]

    assert any(b["batchNumber"] == "MILK-EXP-10D" and b["alertType"] == "NEAR_EXPIRY" for b in mh["nearExpiryAlerts"])
    assert any(o["sku"] == prod_milk.sku and o["alertType"] == "OVERSTOCKED" for o in mh["overstockAlerts"])
    assert any(c["sku"] == prod_oil.sku and c["newCostSantim"] == 19000 for c in mh["recentCostChanges"])

    # 4. Query read-only Daily Close Briefing -> reflects COGS, Gross Profit, Margin % and Alerts
    today_str = datetime.now(timezone.utc).date().isoformat()
    br_res = client.get(f"/api/v1/daily-close/briefing?shift_date={today_str}")
    assert br_res.status_code == 200, br_res.text
    br = br_res.json()

    assert br["whatHappened"]["totalCogsEtb"] == 380.0
    assert br["whatHappened"]["grossProfitEtb"] == 20.0
    assert br["whatHappened"]["grossMarginPct"] == 5.0
    assert "380.00 ETB COGS" in br["whyItHappened"]["grossMarginNarrative"]
    assert len(br["whatToDoTomorrow"]["marginCompressionAlerts"]) >= 1
    assert len(br["whatToDoTomorrow"]["batchHealthAlerts"]) >= 1
    for act in br["whatToDoTomorrow"]["prioritizedActions"]:
        assert act["priority"] in (1, 2, 3)
        assert act["category"] in ("INVENTORY", "CREDIT_COLLECTION", "LIQUIDITY_AUDIT")

    # 5. Confirm read-only boundary: stock on hand unchanged after BI calls
    set_tenant(db_session, tenant_a.id)
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod_oil.id) == 18  # 10 + 10 - 2
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod_milk.id) == 60
