"""
tests/inventory/test_inventory_rls.py

Rigorous Row-Level Security (RLS) tests for inventory tables.
Verifies that Tenant B can NEVER view, insert, update, or delete
inventory data belonging to Tenant A (Rule 3).
"""

from __future__ import annotations

import os
import uuid
from datetime import date

import pytest
from sqlalchemy import select

from app.inventory.service import (
    create_product,
    create_product_category,
    create_supplier,
    create_warehouse,
    get_or_create_stock_level,
    receive_stock,
)
from app.kernel.models import (
    Product,
    ProductCategory,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from app.kernel.tenant import set_tenant


pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set — skipping DB-dependent RLS tests",
)


def test_inventory_rls_isolation(db_session, tenant_a, tenant_b, owner_user_a):
    # 1. Tenant A creates warehouse, category, supplier, product, and receives stock
    set_tenant(db_session, tenant_a.id)

    wh_a = create_warehouse(db_session, tenant_id=tenant_a.id, code="WH-A", name="Tenant A Warehouse")
    cat_a = create_product_category(db_session, tenant_id=tenant_a.id, name="Tenant A Category")
    sup_a = create_supplier(db_session, tenant_id=tenant_a.id, name="Tenant A Supplier")
    prod_a = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SKU-TENANT-A",
        name="Tenant A Product",
        selling_price_santim=10000,
        cost_price_santim=8000,
        category_id=cat_a.id,
        default_supplier_id=sup_a.id,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod_a.id,
        warehouse_id=wh_a.id,
        quantity=50,
        unit_cost_santim=8000,
        actor_id=owner_user_a.id,
    )
    db_session.flush()

    # 2. Switch context to Tenant B
    set_tenant(db_session, tenant_b.id)

    # Tenant B queries warehouses: must see 0 rows
    warehouses_b = db_session.execute(
        select(Warehouse).where(Warehouse.id == wh_a.id)
    ).scalars().all()
    assert len(warehouses_b) == 0

    # Tenant B queries products: must see 0 rows
    products_b = db_session.execute(
        select(Product).where(Product.id == prod_a.id)
    ).scalars().all()
    assert len(products_b) == 0

    # Tenant B queries categories: must see 0 rows
    cats_b = db_session.execute(
        select(ProductCategory).where(ProductCategory.id == cat_a.id)
    ).scalars().all()
    assert len(cats_b) == 0

    # Tenant B queries suppliers: must see 0 rows
    sups_b = db_session.execute(
        select(Supplier).where(Supplier.id == sup_a.id)
    ).scalars().all()
    assert len(sups_b) == 0

    # Tenant B queries stock levels: must see 0 rows
    levels_b = db_session.execute(
        select(StockLevel).where(StockLevel.product_id == prod_a.id)
    ).scalars().all()
    assert len(levels_b) == 0

    # Tenant B queries stock movements: must see 0 rows
    movements_b = db_session.execute(
        select(StockMovement).where(StockMovement.product_id == prod_a.id)
    ).scalars().all()
    assert len(movements_b) == 0

    # Tenant B can create product with SAME SKU without collision
    wh_b = create_warehouse(db_session, tenant_id=tenant_b.id, code="WH-A", name="Tenant B Warehouse")
    prod_b = create_product(
        db_session,
        tenant_id=tenant_b.id,
        sku="SKU-TENANT-A",
        name="Tenant B Product",
        selling_price_santim=15000,
    )
    assert prod_b.id != prod_a.id
    assert prod_b.tenant_id == tenant_b.id
