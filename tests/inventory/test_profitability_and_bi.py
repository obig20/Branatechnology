"""
tests/inventory/test_profitability_and_bi.py

Tests for Business Intelligence, Profitability Analytics,
Sales Velocity, and Margin Risk Alerts.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.inventory.analytics import (
    detect_dead_stock,
    get_category_profitability,
    get_inventory_dashboard_kpis,
    get_margin_alerts,
    get_product_profitability,
    get_sales_velocity,
)
from app.inventory.service import (
    create_invoice_with_items,
    create_product,
    create_product_category,
    create_warehouse,
    receive_stock,
    record_damaged_stock,
)
from app.kernel.models import Retailer
from app.kernel.tenant import set_tenant


@pytest.fixture
def retailer(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)
    ret = Retailer(
        tenant_id=tenant_a.id,
        name="Merkato Supermarket",
        phone="+251911999888",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(ret)
    db_session.flush()
    return ret


def test_dashboard_kpis_and_profitability(db_session, tenant_a, retailer, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="MAIN", name="Main Warehouse")
    cat_food = create_product_category(db_session, tenant_id=tenant_a.id, name="Food & Staples")

    # Product A: High Margin (Selling 200.00 ETB, Cost 120.00 ETB -> 40% margin)
    prod_a = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="RICE-10KG",
        name="Imported Rice 10kg",
        selling_price_santim=20000,
        cost_price_santim=12000,
        category_id=cat_food.id,
        min_stock_level=10,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod_a.id,
        warehouse_id=wh.id,
        quantity=50,
        unit_cost_santim=12000,
    )

    # Product B: Low Margin (Selling 100.00 ETB, Cost 95.00 ETB -> 5% margin)
    prod_b = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SALT-1KG",
        name="Table Salt 1kg",
        selling_price_santim=10000,
        cost_price_santim=9500,
        category_id=cat_food.id,
        min_stock_level=5,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod_b.id,
        warehouse_id=wh.id,
        quantity=100,
        unit_cost_santim=9500,
    )

    # Sale: 20 units of Product A
    create_invoice_with_items(
        db_session,
        tenant_id=tenant_a.id,
        retailer_id=retailer.id,
        invoice_number="INV-BI-001",
        items=[{"product_id": prod_a.id, "quantity": 20, "unit_price_santim": 20000}],
        issued_date=date.today(),
        warehouse_id=wh.id,
        actor_id=owner_user_a.id,
    )

    # Record 2 damaged units of Product B
    record_damaged_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod_b.id,
        warehouse_id=wh.id,
        quantity=2,
        reason="Torn bag in transit",
        actor_id=owner_user_a.id,
    )

    # 1. Query Dashboard KPIs
    kpis = get_inventory_dashboard_kpis(db_session, tenant_a.id)
    assert kpis["active_skus_count"] == 2
    # Stock remaining: Prod A = 30 units @ 120 ETB = 360,000 santim
    # Prod B = 98 units @ 95 ETB = 931,000 santim
    # Total cost valuation = 1,291,000 santim
    assert kpis["total_stock_value_cost_santim"] == 1291000
    assert kpis["period_revenue_santim"] == 400000
    assert kpis["period_cogs_santim"] == 240000
    assert kpis["period_gross_profit_santim"] == 160000
    assert kpis["period_gross_margin_percentage"] == 40.0
    assert kpis["period_loss_cost_santim"] == 2 * 9500  # 19,000 santim

    # 2. Query Product Profitability
    prod_profit = get_product_profitability(db_session, tenant_a.id)
    assert len(prod_profit) == 1
    assert prod_profit[0]["sku"] == "RICE-10KG"
    assert prod_profit[0]["gross_profit_santim"] == 160000
    assert prod_profit[0]["gross_margin_percentage"] == 40.0

    # 3. Query Category Profitability
    cat_profit = get_category_profitability(db_session, tenant_a.id)
    assert len(cat_profit) == 1
    assert cat_profit[0]["name"] == "Food & Staples"
    assert cat_profit[0]["gross_profit_santim"] == 160000


def test_velocity_dead_stock_and_margin_alerts(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="DEPOT", name="Main Depot")

    # Item with stock and 0 sales -> Dead stock
    prod_dead = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SLOW-01",
        name="Slow Moving Widget",
        selling_price_santim=50000,
        cost_price_santim=40000,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod_dead.id,
        warehouse_id=wh.id,
        quantity=25,
        unit_cost_santim=40000,
    )

    # Item priced below cost -> Margin alert
    prod_loss = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="LOSS-LEADER",
        name="Loss Leader Flour",
        selling_price_santim=30000,  # 300.00 ETB
        cost_price_santim=35000,     # 350.00 ETB
    )

    # 1. Detect dead stock
    dead = detect_dead_stock(db_session, tenant_a.id, days_inactive=30)
    assert len(dead) >= 1
    dead_item = next(d for d in dead if d["sku"] == "SLOW-01")
    assert dead_item["on_hand"] == 25
    assert dead_item["trapped_capital_santim"] == 25 * 40000  # 1,000,000 santim (10,000 ETB)

    # 2. Sales velocity
    vel = get_sales_velocity(db_session, tenant_a.id, days=30)
    slow_entry = next(v for v in vel if v["sku"] == "SLOW-01")
    assert slow_entry["status"] == "DEAD_STOCK"

    # 3. Margin alerts
    alerts = get_margin_alerts(db_session, tenant_a.id)
    below_cost_alert = next(a for a in alerts if a["sku"] == "LOSS-LEADER")
    assert below_cost_alert["type"] == "SELLING_BELOW_COST"
    assert below_cost_alert["severity"] == "CRITICAL"
    assert below_cost_alert["unit_loss_santim"] == 5000
