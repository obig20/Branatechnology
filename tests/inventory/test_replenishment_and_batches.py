"""
tests/inventory/test_replenishment_and_batches.py

Tests for Smart Replenishment, Reorder Points, Expiry Tracking (FEFO),
and Physical Stock Count Audits.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.inventory.replenishment import (
    audit_physical_count,
    calculate_reorder_point,
    generate_reorder_recommendations,
    get_expiring_batches,
)
from app.inventory.service import (
    add_uom_conversion,
    create_product,
    create_supplier,
    create_warehouse,
    dispatch_stock,
    get_total_stock_on_hand,
    receive_stock,
)
from app.kernel.models import ProductBatch
from app.kernel.tenant import set_tenant


def test_reorder_point_calculation():
    # Velocity = 10 units/day, Lead time = 7 days, Min stock = 20, Safety buffer = 3 days
    # Lead demand = 10 * 7 = 70
    # Safety stock = max(20, 10 * 3) = 30
    # ROP = 70 + 30 = 100
    rop = calculate_reorder_point(daily_velocity=10.0, lead_time_days=7, min_stock_level=20)
    assert rop == 100


def test_reorder_recommendations_with_packaging(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="MAIN", name="Depot")
    sup = create_supplier(db_session, tenant_id=tenant_a.id, name="BGI Ethiopia", lead_time_days=5)

    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="CASTEL-BEER",
        name="Castel Beer 330ml",
        selling_price_santim=5000,
        cost_price_santim=3500,
        base_uom="bottle",
        default_supplier_id=sup.id,
        min_stock_level=50,
        max_stock_level=240,
    )

    # 1 carton = 24 bottles
    add_uom_conversion(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        uom_name="carton",
        multiplier_to_base=24.0,
    )

    # Receive only 20 bottles (below min stock level of 50)
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=20,
        unit_cost_santim=3500,
    )

    recs = generate_reorder_recommendations(db_session, tenant_a.id)
    assert len(recs) == 1
    rec = recs[0]
    assert rec["sku"] == "CASTEL-BEER"
    assert rec["supplier_name"] == "BGI Ethiopia"
    # Target stock is 240, on hand is 20 -> needed 220 bottles
    # 220 / 24 = 9.16 -> rounded up to 10 cartons = 240 bottles
    assert rec["recommended_order_quantity"] == 240
    assert "10 cartons" in rec["packaging_suggestion"]
    assert rec["estimated_cost_santim"] == 240 * 3500


def test_expiring_batches_monitor(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="MAIN", name="Depot")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="YOGURT-500",
        name="Fresh Yogurt 500g",
        selling_price_santim=8000,
        cost_price_santim=5500,
        is_batch_tracked=True,
    )

    today = date.today()

    # Batch 1: Expired 5 days ago (10 units)
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=10,
        unit_cost_santim=5500,
        batch_number="BATCH-EXP",
        expiry_date=today - timedelta(days=5),
    )

    # Batch 2: Expiring in 15 days (20 units - Critical)
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=20,
        unit_cost_santim=5500,
        batch_number="BATCH-CRIT",
        expiry_date=today + timedelta(days=15),
    )

    # Batch 3: Expiring in 45 days (30 units - Warning)
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=30,
        unit_cost_santim=5500,
        batch_number="BATCH-WARN",
        expiry_date=today + timedelta(days=45),
    )

    batches = get_expiring_batches(db_session, tenant_a.id, days_threshold=60)
    assert len(batches) == 3

    b_exp = next(b for b in batches if b["batch_number"] == "BATCH-EXP")
    assert b_exp["status"] == "EXPIRED"

    b_crit = next(b for b in batches if b["batch_number"] == "BATCH-CRIT")
    assert b_crit["status"] == "CRITICAL"

    b_warn = next(b for b in batches if b["batch_number"] == "BATCH-WARN")
    assert b_warn["status"] == "WARNING"


def test_physical_stock_count_audit(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="MAIN", name="Main Warehouse")
    prod1 = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="AUDIT-01",
        name="Audited Item 1",
        selling_price_santim=10000,
        cost_price_santim=7000,
    )
    prod2 = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="AUDIT-02",
        name="Audited Item 2",
        selling_price_santim=20000,
        cost_price_santim=15000,
    )

    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod1.id,
        warehouse_id=wh.id,
        quantity=50,
        unit_cost_santim=7000,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod2.id,
        warehouse_id=wh.id,
        quantity=30,
        unit_cost_santim=15000,
    )

    # Physical count: Item 1 has 48 (shortage of 2), Item 2 has 32 (surplus of 2)
    # Auto-adjust set to True
    audit_res = audit_physical_count(
        db_session,
        tenant_id=tenant_a.id,
        warehouse_id=wh.id,
        count_records=[
            {"product_id": prod1.id, "physical_quantity": 48},
            {"product_id": prod2.id, "physical_quantity": 32},
        ],
        actor_id=owner_user_a.id,
        auto_adjust=True,
    )

    assert audit_res["total_shortage_units"] == 2
    assert audit_res["total_shortage_value_santim"] == 2 * 7000  # 14,000 santim
    assert audit_res["total_surplus_units"] == 2
    assert audit_res["total_surplus_value_santim"] == 2 * 15000  # 30,000 santim

    # Verify database stock levels were auto-adjusted
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod1.id) == 48
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod2.id) == 32


def test_physical_stock_count_without_auto_adjust(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="AUDIT-NO-ADJ", name="Audit Warehouse")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="COUNT-TEST",
        name="Count Test Item",
        selling_price_santim=5000,
        cost_price_santim=3000,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=100,
        unit_cost_santim=3000,
    )

    # Physical count shows 95 (shortage of 5), but auto_adjust=False
    audit_res = audit_physical_count(
        db_session,
        tenant_id=tenant_a.id,
        warehouse_id=wh.id,
        count_records=[{"product_id": prod.id, "physical_quantity": 95}],
        actor_id=owner_user_a.id,
        auto_adjust=False,
    )

    assert audit_res["total_shortage_units"] == 5
    assert audit_res["total_shortage_value_santim"] == 15000  # 5 * 3000

    # Stock on hand must remain 100 unchanged because auto_adjust was False
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 100


def test_batch_quarantine_blocks_dispatch(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="QUAR-WH", name="Quarantine Test WH")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="MED-01",
        name="Antibiotic Capsule Box",
        selling_price_santim=50000,
        cost_price_santim=30000,
        is_batch_tracked=True,
    )

    # Batch 1 expires earlier (in 10 days), but is quarantined
    today = date.today()
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=10,
        unit_cost_santim=30000,
        batch_number="BATCH-QUARANTINED",
        expiry_date=today + timedelta(days=10),
        actor_id=owner_user_a.id,
    )
    # Quarantine batch 1
    batch1 = db_session.execute(
        select(ProductBatch).where(
            ProductBatch.tenant_id == tenant_a.id,
            ProductBatch.batch_number == "BATCH-QUARANTINED",
        )
    ).scalar_one()
    batch1.is_quarantined = True
    db_session.flush()

    # Batch 2 expires later (in 30 days) and is healthy
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=15,
        unit_cost_santim=30000,
        batch_number="BATCH-HEALTHY",
        expiry_date=today + timedelta(days=30),
        actor_id=owner_user_a.id,
    )

    # Dispatch 5 units. FEFO should skip quarantined BATCH-QUARANTINED and pick BATCH-HEALTHY
    mov = dispatch_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=5,
        actor_id=owner_user_a.id,
    )

    assert mov.batch_id is not None
    batch2 = db_session.execute(
        select(ProductBatch).where(
            ProductBatch.tenant_id == tenant_a.id,
            ProductBatch.batch_number == "BATCH-HEALTHY",
        )
    ).scalar_one()
    assert mov.batch_id == batch2.id
    assert batch2.remaining_quantity == 10
    # Batch 1 remaining quantity untouched
    assert batch1.remaining_quantity == 10
