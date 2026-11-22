"""
tests/inventory/test_inventory_service.py

Functional tests for the Inventory Core Service.
Verifies stock movements, double-entry ledger, WAC calculations,
insufficient stock guards, transfers, and integrated invoicing.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.inventory.exceptions import (
    DuplicateSKUError,
    InsufficientStockError,
    ProductNotFoundError,
    StockAdjustmentForbiddenError,
)
from app.inventory.service import (
    add_uom_conversion,
    adjust_stock,
    convert_quantity,
    create_invoice_with_items,
    create_product,
    create_product_category,
    create_purchase_order,
    create_supplier,
    create_warehouse,
    dispatch_stock,
    get_or_create_stock_level,
    get_product,
    get_product_by_sku,
    get_total_stock_on_hand,
    list_products,
    list_warehouses,
    receive_purchase_order_items,
    receive_stock,
    record_damaged_stock,
    record_expired_stock,
    transfer_stock,
)
from app.kernel.enums import InvoiceState, PurchaseOrderStatus, StockMovementType
from app.kernel.models import Retailer, StockLevel, StockMovement
from app.kernel.tenant import set_tenant


@pytest.fixture
def retailer(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)
    ret = Retailer(
        tenant_id=tenant_a.id,
        name="Test Retailer Merkato",
        phone="+251911000111",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(ret)
    db_session.flush()
    return ret


def test_warehouse_management(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)

    wh1 = create_warehouse(db_session, tenant_id=tenant_a.id, code="WH-MAIN", name="Central Depot", is_primary=True)
    assert wh1.id is not None
    assert wh1.code == "WH-MAIN"
    assert wh1.is_primary is True

    # Creating a second warehouse with is_primary=True unsets primary on the first
    wh2 = create_warehouse(db_session, tenant_id=tenant_a.id, code="WH-SHOP", name="Merkato Shop", is_primary=True)
    db_session.refresh(wh1)
    assert wh1.is_primary is False
    assert wh2.is_primary is True

    warehouses = list_warehouses(db_session, tenant_a.id)
    assert len(warehouses) == 2


def test_product_catalog_and_uom_conversion(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)

    cat = create_product_category(db_session, tenant_id=tenant_a.id, name="Beverages", code="BEV")
    sup = create_supplier(db_session, tenant_id=tenant_a.id, name="Habesha Breweries", lead_time_days=3)

    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="HAB-LAG-330",
        name="Habesha Cold Gold 330ml",
        selling_price_santim=4500,  # 45.00 ETB
        cost_price_santim=3200,     # 32.00 ETB
        base_uom="bottle",
        category_id=cat.id,
        default_supplier_id=sup.id,
        barcode="1234567890123",
    )
    assert prod.id is not None
    assert prod.sku == "HAB-LAG-330"

    # Duplicate SKU raises error
    with pytest.raises(DuplicateSKUError):
        create_product(
            db_session,
            tenant_id=tenant_a.id,
            sku="HAB-LAG-330",
            name="Duplicate Item",
            selling_price_santim=5000,
        )

    # Add UOM conversion: 1 crate = 24 bottles
    add_uom_conversion(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        uom_name="crate",
        multiplier_to_base=24.0,
    )

    # 5 crates -> 120 bottles
    bottles = convert_quantity(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        quantity=5,
        from_uom="crate",
        to_uom="bottle",
    )
    assert bottles == 120

    # 48 bottles -> 2 crates
    crates = convert_quantity(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        quantity=48,
        from_uom="bottle",
        to_uom="crate",
    )
    assert crates == 2


def test_stock_receipt_wac_and_movements(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="DEPOT", name="Main Depot")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="OIL-5L",
        name="Sunflower Cooking Oil 5L",
        selling_price_santim=120000,  # 1,200.00 ETB
        cost_price_santim=0,
        base_uom="jerrycan",
    )

    # First receipt: 100 units @ 800.00 ETB (80,000 santim)
    mov1 = receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=100,
        unit_cost_santim=80000,
        batch_number="BATCH-001",
        actor_id=owner_user_a.id,
    )
    assert mov1.movement_type == StockMovementType.RECEIPT.value
    assert mov1.quantity == 100
    assert mov1.total_cost_santim == 8000000

    db_session.refresh(prod)
    assert prod.cost_price_santim == 80000
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 100

    # Second receipt: 100 units @ 1,000.00 ETB (100,000 santim)
    # Moving average: (100*80,000 + 100*100,000)/200 = 90,000 santim (900.00 ETB)
    mov2 = receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=100,
        unit_cost_santim=100000,
        batch_number="BATCH-002",
        actor_id=owner_user_a.id,
    )
    db_session.refresh(prod)
    assert prod.cost_price_santim == 90000
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 200


def test_stock_dispatch_and_insufficient_stock_guard(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="STORE-1", name="Store 1")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SUGAR-50KG",
        name="Wonji Sugar 50kg Sack",
        selling_price_santim=600000,
        cost_price_santim=450000,
        base_uom="sack",
    )

    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=20,
        unit_cost_santim=450000,
        actor_id=owner_user_a.id,
    )

    # Dispatch 15 units
    disp = dispatch_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=15,
        actor_id=owner_user_a.id,
    )
    assert disp.movement_type == StockMovementType.SALE_DISPATCH.value
    assert disp.quantity == 15
    assert disp.unit_cost_santim == 450000

    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 5

    # Attempting to dispatch 10 units when only 5 left raises InsufficientStockError
    with pytest.raises(InsufficientStockError) as exc_info:
        dispatch_stock(
            db_session,
            tenant_id=tenant_a.id,
            product_id=prod.id,
            warehouse_id=wh.id,
            quantity=10,
            actor_id=owner_user_a.id,
        )
    assert "Insufficient stock" in str(exc_info.value)


def test_stock_transfer_between_warehouses(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh_src = create_warehouse(db_session, tenant_id=tenant_a.id, code="DEPOT", name="Central Depot")
    wh_dst = create_warehouse(db_session, tenant_id=tenant_a.id, code="BRANCH", name="Piassa Branch")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="RICE-25KG",
        name="Basmati Rice 25kg",
        selling_price_santim=350000,
        cost_price_santim=280000,
        base_uom="bag",
    )

    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh_src.id,
        quantity=50,
        unit_cost_santim=280000,
    )

    # Transfer 20 bags from depot to branch
    out_mov, in_mov = transfer_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        source_warehouse_id=wh_src.id,
        dest_warehouse_id=wh_dst.id,
        quantity=20,
        actor_id=owner_user_a.id,
        reason="Branch replenishment",
    )
    assert out_mov.movement_type == StockMovementType.TRANSFER_OUT.value
    assert in_mov.movement_type == StockMovementType.TRANSFER_IN.value

    sl_src = get_or_create_stock_level(db_session, tenant_id=tenant_a.id, warehouse_id=wh_src.id, product_id=prod.id)
    sl_dst = get_or_create_stock_level(db_session, tenant_id=tenant_a.id, warehouse_id=wh_dst.id, product_id=prod.id)

    assert sl_src.quantity_on_hand == 30
    assert sl_dst.quantity_on_hand == 20
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 50


def test_stock_adjustments_and_damage_write_offs(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="MAIN", name="Main Warehouse")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SOAP-BOX",
        name="Laundry Soap (Box of 24)",
        selling_price_santim=180000,
        cost_price_santim=120000,
        base_uom="box",
    )

    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=40,
        unit_cost_santim=120000,
    )

    # Adjust physical count from 40 to 38 (missing 2 boxes) - must fail without reason
    with pytest.raises(StockAdjustmentForbiddenError):
        adjust_stock(
            db_session,
            tenant_id=tenant_a.id,
            product_id=prod.id,
            warehouse_id=wh.id,
            physical_quantity=38,
            reason="",
        )

    # With valid reason
    adj = adjust_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        physical_quantity=38,
        reason="Physical audit discrepancy count by supervisor",
        actor_id=owner_user_a.id,
    )
    assert adj is not None
    assert adj.movement_type == StockMovementType.ADJUSTMENT.value
    assert adj.quantity == 2
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 38

    # Record 3 damaged boxes
    dmg = record_damaged_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=3,
        reason="Water damage during heavy rain",
        actor_id=owner_user_a.id,
    )
    assert dmg.movement_type == StockMovementType.DAMAGE.value
    assert dmg.quantity == 3
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 35


def test_integrated_invoicing_with_inventory_dispatch(db_session, tenant_a, retailer, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="WH-SALE", name="Sales Depot")
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="MILK-CARTON",
        name="UHT Whole Milk Carton (12x1L)",
        selling_price_santim=150000,  # 1,500.00 ETB
        cost_price_santim=110000,     # 1,100.00 ETB
        base_uom="carton",
    )

    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        warehouse_id=wh.id,
        quantity=100,
        unit_cost_santim=110000,
    )

    # Create Invoice for 10 cartons: Revenue = 15,000 ETB (1,500,000 santim)
    # COGS = 11,000 ETB (1,100,000 santim), Gross Profit = 4,000 ETB (400,000 santim)
    invoice = create_invoice_with_items(
        db_session,
        tenant_id=tenant_a.id,
        retailer_id=retailer.id,
        invoice_number="INV-2026-0001",
        items=[
            {
                "product_id": prod.id,
                "quantity": 10,
                "unit_price_santim": 150000,
            }
        ],
        issued_date=date.today(),
        warehouse_id=wh.id,
        actor_id=owner_user_a.id,
    )

    assert invoice.id is not None
    assert invoice.amount_santim == 1500000
    assert len(invoice.items) == 1

    item = invoice.items[0]
    assert item.quantity == 10
    assert item.unit_price_santim == 150000
    assert item.unit_cost_santim == 110000
    assert item.subtotal_santim == 1500000
    assert item.gross_profit_santim == 400000

    # Verify inventory was automatically dispatched from the warehouse
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 90


def test_purchase_order_lifecycle(db_session, tenant_a, owner_user_a):
    set_tenant(db_session, tenant_a.id)

    wh = create_warehouse(db_session, tenant_id=tenant_a.id, code="PO-WH", name="PO Main Depot")
    sup = create_supplier(db_session, tenant_id=tenant_a.id, name="Sugar Factory Ltd", lead_time_days=5)
    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SUGAR-50KG",
        name="White Refined Sugar 50kg Bag",
        selling_price_santim=800000,
        cost_price_santim=650000,
        base_uom="bag",
    )

    po = create_purchase_order(
        db_session,
        tenant_id=tenant_a.id,
        supplier_id=sup.id,
        warehouse_id=wh.id,
        order_number="PO-2026-001",
        items=[
            {
                "product_id": prod.id,
                "quantity_ordered": 100,
                "unit_cost_santim": 650000,
            }
        ],
        actor_id=owner_user_a.id,
    )

    assert po.status == PurchaseOrderStatus.DRAFT.value
    assert po.total_amount_santim == 65000000  # 650,000 ETB
    assert len(po.items) == 1
    assert po.items[0].quantity_received == 0

    # Partial receipt: 40 bags arrive
    po = receive_purchase_order_items(
        db_session,
        tenant_id=tenant_a.id,
        purchase_order_id=po.id,
        receipts=[{"po_item_id": po.items[0].id, "quantity_received": 40}],
        actor_id=owner_user_a.id,
    )
    assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED.value
    assert po.items[0].quantity_received == 40
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 40

    # Final receipt: remaining 60 bags arrive
    po = receive_purchase_order_items(
        db_session,
        tenant_id=tenant_a.id,
        purchase_order_id=po.id,
        receipts=[{"po_item_id": po.items[0].id, "quantity_received": 60}],
        actor_id=owner_user_a.id,
    )
    assert po.status == PurchaseOrderStatus.RECEIVED.value
    assert po.items[0].quantity_received == 100
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod.id) == 100


def test_uom_custom_selling_price_override(db_session, tenant_a):
    set_tenant(db_session, tenant_a.id)

    prod = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="SOAP-BAR",
        name="Laundry Soap Bar",
        selling_price_santim=2500,  # 25 ETB per piece
        cost_price_santim=1800,     # 18 ETB per piece
        base_uom="piece",
    )

    # Box conversion with custom discounted wholesale selling price
    conv = add_uom_conversion(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        uom_name="box",
        multiplier_to_base=24.0,
        barcode="600123456789",
        selling_price_santim=55000,  # 550.00 ETB (instead of 24 * 25 = 600 ETB)
    )

    assert conv.id is not None
    assert conv.uom_name == "box"
    assert conv.multiplier_to_base == Decimal("24.0")
    assert conv.selling_price_santim == 55000

    # Test quantity conversion helper
    qty_in_base = convert_quantity(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod.id,
        quantity=5,
        from_uom="box",
        to_uom="piece",
    )
    assert qty_in_base == 120
