"""
tests/api/test_expenses_and_voids_api.py

Integration tests for Module 013:
  - Daily Cash Expenses / Petty Cash Outflows (POST / GET /api/v1/expenses)
  - Controlled POS Void/Refunds (POST /api/v1/pos/sales/{invoice_id}/void)
  - Daily Close Expected Cash deduction (Cash In - Expenses - Prior-Day Voids)
  - AI Daily Close Briefing expense & void insights
  - RBAC enforcement & Multi-tenant RLS isolation
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, receive_stock
from app.kernel.enums import InvoiceState, PaymentState
from app.kernel.models import Invoice, PaymentLine, Product, StockLevel, User, Warehouse
from app.kernel.pos import POSItemInput, POSTenderInput, execute_pos_checkout
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


def _setup_pos_product(db_session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, sku: str = "EXP-SKU-1"):
    set_tenant(db_session, tenant_id)
    wh = db_session.execute(
        select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.code == "WH-EXP")
    ).scalar_one_or_none()
    if not wh:
        wh = create_warehouse(db_session, tenant_id=tenant_id, code="WH-EXP", name="Expense Test WH", is_primary=True)

    prod = db_session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.sku == sku)
    ).scalar_one_or_none()
    if not prod:
        prod = create_product(
            db_session,
            tenant_id=tenant_id,
            sku=sku,
            barcode="8881234567890",
            name="Test Coffee 1kg",
            selling_price_santim=100000,  # 1000.00 ETB
            cost_price_santim=70000,
            min_stock_level=2,
        )
        receive_stock(
            db_session,
            tenant_id=tenant_id,
            product_id=prod.id,
            warehouse_id=wh.id,
            quantity=10,
            unit_cost_santim=70000,
            actor_id=user_id,
        )
    db_session.commit()
    return wh, prod


def test_cash_expense_integer_santim_and_idempotency(
    client: TestClient,
    db_session: Session,
    owner_user_a: User,
):
    authenticate_client(client, db_session, owner_user_a)
    today_str = datetime.now(timezone.utc).date().isoformat()
    idem_key = str(uuid.uuid4())

    resp = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": idem_key,
            "amount": 150.50,
            "category": "transport",
            "note": "Bajaj delivery to Bole",
            "reference": "VCH-001",
            "expenseDate": today_str,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["amountSantim"] == 15050
    assert data["amountEtb"] == 150.5
    assert data["category"] == "transport"
    assert data["isIdempotentReplay"] is False

    # Replay same idempotencyKey -> idempotent replay, no duplicate sum
    replay = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": idem_key,
            "amount": 150.50,
            "category": "transport",
            "note": "Bajaj delivery to Bole",
            "expenseDate": today_str,
        },
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["isIdempotentReplay"] is True

    listed = client.get(f"/api/v1/expenses?date_str={today_str}")
    assert listed.status_code == 200
    list_data = listed.json()
    assert list_data["totalExpensesSantim"] == 15050
    assert list_data["breakdownEtb"]["transport"] == 150.5
    assert len(list_data["expenses"]) == 1


def test_cashier_expense_rbac_cap(
    client: TestClient,
    db_session: Session,
    cashier_user_a: User,
    owner_user_a: User,
):
    today_str = datetime.now(timezone.utc).date().isoformat()

    # Cashier <= 1000 ETB allowed
    authenticate_client(client, db_session, cashier_user_a)
    ok_resp = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "amount": 500.00,
            "category": "supplies",
            "note": "Packaging bags",
            "expenseDate": today_str,
        },
    )
    assert ok_resp.status_code == 201, ok_resp.text

    # Cashier > 1000 ETB blocked (403)
    blocked_resp = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "amount": 1200.00,
            "category": "utilities",
            "note": "Electricity bill",
            "expenseDate": today_str,
        },
    )
    assert blocked_resp.status_code == 403

    # Owner > 1000 ETB allowed
    authenticate_client(client, db_session, owner_user_a)
    owner_resp = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "amount": 1200.00,
            "category": "utilities",
            "note": "Electricity bill",
            "expenseDate": today_str,
        },
    )
    assert owner_resp.status_code == 201


def test_daily_close_expected_cash_deducts_expenses_and_briefing(
    client: TestClient,
    db_session: Session,
    owner_user_a: User,
):
    authenticate_client(client, db_session, owner_user_a)
    wh, prod = _setup_pos_product(db_session, owner_user_a.tenant_id, owner_user_a.id, sku="EXP-DC-1")
    today_str = datetime.now(timezone.utc).date().isoformat()

    # Cash POS sale: 2 * 1000 ETB = 2000.00 ETB
    set_tenant(db_session, owner_user_a.tenant_id)
    execute_pos_checkout(
        db_session,
        tenant_id=owner_user_a.tenant_id,
        user_id=owner_user_a.id,
        user_role="owner",
        warehouse_id=wh.id,
        idempotency_key=str(uuid.uuid4()),
        items=[POSItemInput(product_id=prod.id, quantity=2)],
        tenders=[POSTenderInput(payment_method="cash", amount_santim=200000)],
    )
    db_session.commit()

    # Record 400.00 ETB expense (20% of 2000 ETB -> triggers >15% briefing insight)
    exp_resp = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "amount": 400.00,
            "category": "transport",
            "note": "Van transport",
            "expenseDate": today_str,
        },
    )
    assert exp_resp.status_code == 201

    preview = client.get(f"/api/v1/daily-close/preview?shift_date={today_str}").json()
    assert preview["cashInflowsEtb"] == 2000.0
    assert preview["totalExpensesEtb"] == 400.0
    assert preview["expectedCashEtb"] == 1600.0

    briefing = client.get(f"/api/v1/daily-close/briefing?shift_date={today_str}").json()
    assert briefing["whatHappened"]["cashExpensesEtb"] == 400.0
    assert briefing["whatHappened"]["netCashFlowEtb"] == 1600.0
    assert "expense" in briefing["whyItHappened"]["expenseInsightNarrative"].lower()


def test_pos_void_rbac_stock_restore_and_no_double_deduction(
    client: TestClient,
    db_session: Session,
    cashier_user_a: User,
    owner_user_a: User,
):
    wh, prod = _setup_pos_product(db_session, owner_user_a.tenant_id, owner_user_a.id, sku="EXP-VOID-1")
    today_str = datetime.now(timezone.utc).date().isoformat()

    set_tenant(db_session, owner_user_a.tenant_id)
    sale = execute_pos_checkout(
        db_session,
        tenant_id=owner_user_a.tenant_id,
        user_id=owner_user_a.id,
        user_role="owner",
        warehouse_id=wh.id,
        idempotency_key=str(uuid.uuid4()),
        items=[POSItemInput(product_id=prod.id, quantity=3)],
        tenders=[POSTenderInput(payment_method="cash", amount_santim=300000)],
    )
    db_session.commit()

    # Stock dropped from 10 to 7
    sl = db_session.execute(
        select(StockLevel).where(StockLevel.product_id == prod.id, StockLevel.warehouse_id == wh.id)
    ).scalar_one()
    assert sl.quantity_on_hand == 7

    # Cashier cannot void (403)
    authenticate_client(client, db_session, cashier_user_a)
    cashier_void = client.post(
        f"/api/v1/pos/sales/{sale.invoice_id}/void",
        json={"reason": "Customer returned", "idempotencyKey": str(uuid.uuid4())},
    )
    assert cashier_void.status_code == 403

    # Owner voids sale -> stock restored to 10
    authenticate_client(client, db_session, owner_user_a)
    void_key = str(uuid.uuid4())
    owner_void = client.post(
        f"/api/v1/pos/sales/{sale.invoice_id}/void",
        json={"reason": "Wrong SKU scanned", "idempotencyKey": void_key},
    )
    assert owner_void.status_code == 200, owner_void.text
    vdata = owner_void.json()
    assert vdata["ok"] is True
    assert vdata["restoredUnits"] == 3
    assert vdata["totalEtb"] == 3000.0

    db_session.expire_all()
    set_tenant(db_session, owner_user_a.tenant_id)
    inv = db_session.get(Invoice, sale.invoice_id)
    assert inv is not None and inv.state == InvoiceState.VOID

    sl_after = db_session.execute(
        select(StockLevel).where(StockLevel.product_id == prod.id, StockLevel.warehouse_id == wh.id)
    ).scalar_one()
    assert sl_after.quantity_on_hand == 10

    pl = db_session.execute(
        select(PaymentLine).where(PaymentLine.tenant_id == owner_user_a.tenant_id)
    ).scalar_one()
    assert pl.state == PaymentState.REJECTED

    # Same-day voided cash sale must be 0.00 ETB expectedCash (no double subtraction!)
    preview = client.get(f"/api/v1/daily-close/preview?shift_date={today_str}").json()
    assert preview["expectedCashEtb"] == 0.0
    assert preview["voidedCashRefundsEtb"] == 0.0

    briefing = client.get(f"/api/v1/daily-close/briefing?shift_date={today_str}").json()
    assert briefing["whatHappened"]["voidedSalesCount"] == 1


def test_rls_isolation_across_tenants(
    client: TestClient,
    db_session: Session,
    owner_user_a: User,
    owner_user_b: User,
):
    today_str = datetime.now(timezone.utc).date().isoformat()
    authenticate_client(client, db_session, owner_user_a)
    exp = client.post(
        "/api/v1/expenses",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "amount": 250.00,
            "category": "other",
            "note": "Tenant A secret expense",
            "expenseDate": today_str,
        },
    )
    assert exp.status_code == 201

    # Tenant B must see 0 expenses for Tenant A
    authenticate_client(client, db_session, owner_user_b)
    b_list = client.get(f"/api/v1/expenses?date_str={today_str}")
    assert b_list.status_code == 200
    assert b_list.json()["totalExpensesSantim"] == 0
    assert b_list.json()["expenses"] == []
