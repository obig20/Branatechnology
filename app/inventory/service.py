"""
app/inventory/service.py

Core domain services for the Business Control & Inventory Intelligence Platform.
Enforces double-entry inventory ledger, deterministic Moving Weighted Average Cost,
Row-Level Security, and append-only audit tracking.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory.costing import (
    calculate_gross_margin_percentage,
    calculate_gross_profit,
    calculate_inventory_valuation,
    calculate_moving_average_cost,
)
from app.inventory.exceptions import (
    BatchExpiredError,
    BatchNotFoundError,
    DuplicateSKUError,
    InsufficientStockError,
    InvalidUOMError,
    ProductNotFoundError,
    PurchaseOrderNotFoundError,
    StockAdjustmentForbiddenError,
    SupplierNotFoundError,
    WarehouseNotFoundError,
)
from app.kernel.enums import EvidenceLevel, InvoiceState, PurchaseOrderStatus, StockMovementType
from app.kernel.events import append_event
from app.kernel.models import (
    Event,
    Invoice,
    InvoiceItem,
    Product,
    ProductBatch,
    ProductCategory,
    ProductUOMConversion,
    PurchaseOrder,
    PurchaseOrderItem,
    StockLevel,
    StockMovement,
    Supplier,
    Warehouse,
)
from app.kernel.tenant import set_tenant

STOCK_RECEIVE_ALLOWED_ROLES: frozenset[str] = frozenset(
    {"owner", "manager", "admin", "warehouse_manager", "storekeeper"}
)
SUPPLIER_PAYMENT_STATUSES: frozenset[str] = frozenset(
    {"paid_cash", "paid_transfer", "supplier_credit"}
)
MARGIN_COMPRESSION_THRESHOLD_PCT = 10.0


def assert_stock_modify_role(user_role: str | None) -> None:
    """Enforces RBAC: only Owners, Managers, Warehouse Managers, and Storekeepers may modify inventory."""
    clean_role = (user_role or "").strip().lower()
    if clean_role not in STOCK_RECEIVE_ALLOWED_ROLES:
        raise PermissionError(
            "Insufficient permissions: Cashiers cannot receive stock or modify unit costs."
        )


# ---------------------------------------------------------------------------
# Warehouse Management
# ---------------------------------------------------------------------------
def create_warehouse(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    code: str,
    name: str,
    location: str | None = None,
    is_primary: bool = False,
) -> Warehouse:
    code = code.strip().upper()
    name = name.strip()

    if is_primary:
        # Clear any existing primary warehouse for this tenant
        existing_primaries = session.execute(
            select(Warehouse).where(
                Warehouse.tenant_id == tenant_id,
                Warehouse.is_primary.is_(True),
            )
        ).scalars().all()
        for wh in existing_primaries:
            wh.is_primary = False

    warehouse = Warehouse(
        tenant_id=tenant_id,
        code=code,
        name=name,
        location=location,
        is_primary=is_primary,
        is_active=True,
    )
    session.add(warehouse)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="warehouse.created",
        aggregate_type="warehouse",
        aggregate_id=warehouse.id,
        payload={"code": code, "name": name, "is_primary": is_primary},
    )
    return warehouse


def get_warehouse(session: Session, tenant_id: uuid.UUID, warehouse_id: uuid.UUID) -> Warehouse | None:
    return session.execute(
        select(Warehouse).where(
            Warehouse.tenant_id == tenant_id,
            Warehouse.id == warehouse_id,
            Warehouse.is_active.is_(True),
        )
    ).scalar_one_or_none()


def get_primary_warehouse(session: Session, tenant_id: uuid.UUID) -> Warehouse | None:
    wh = session.execute(
        select(Warehouse).where(
            Warehouse.tenant_id == tenant_id,
            Warehouse.is_primary.is_(True),
            Warehouse.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if not wh:
        wh = session.execute(
            select(Warehouse).where(
                Warehouse.tenant_id == tenant_id,
                Warehouse.is_active.is_(True),
            ).order_by(Warehouse.created_at.asc())
        ).scalars().first()
    return wh


def list_warehouses(session: Session, tenant_id: uuid.UUID, active_only: bool = True) -> list[Warehouse]:
    stmt = select(Warehouse).where(Warehouse.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(Warehouse.is_active.is_(True))
    return list(session.execute(stmt.order_by(Warehouse.code.asc())).scalars().all())


# ---------------------------------------------------------------------------
# Categories & Suppliers
# ---------------------------------------------------------------------------
def create_product_category(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    name: str,
    code: str | None = None,
) -> ProductCategory:
    category = ProductCategory(
        tenant_id=tenant_id,
        name=name.strip(),
        code=code.strip().upper() if code else None,
    )
    session.add(category)
    session.flush()
    return category


def list_product_categories(session: Session, tenant_id: uuid.UUID) -> list[ProductCategory]:
    stmt = select(ProductCategory).where(ProductCategory.tenant_id == tenant_id).order_by(ProductCategory.name.asc())
    return list(session.execute(stmt).scalars().all())


def create_supplier(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    name: str,
    phone: str | None = None,
    tin_number: str | None = None,
    lead_time_days: int = 7,
    payment_terms_days: int = 0,
) -> Supplier:
    supplier = Supplier(
        tenant_id=tenant_id,
        name=name.strip(),
        phone=phone.strip() if phone else None,
        tin_number=tin_number.strip() if tin_number else None,
        lead_time_days=max(1, lead_time_days),
        payment_terms_days=max(0, payment_terms_days),
        is_active=True,
    )
    session.add(supplier)
    session.flush()
    return supplier


def list_suppliers(session: Session, tenant_id: uuid.UUID, active_only: bool = True) -> list[Supplier]:
    stmt = select(Supplier).where(Supplier.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(Supplier.is_active.is_(True))
    return list(session.execute(stmt.order_by(Supplier.name.asc())).scalars().all())


# ---------------------------------------------------------------------------
# Product Catalog & Units of Measure
# ---------------------------------------------------------------------------
def create_product(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    sku: str,
    name: str,
    selling_price_santim: int,
    cost_price_santim: int = 0,
    base_uom: str = "piece",
    category_id: uuid.UUID | None = None,
    default_supplier_id: uuid.UUID | None = None,
    barcode: str | None = None,
    description: str | None = None,
    min_stock_level: int = 0,
    max_stock_level: int = 0,
    is_batch_tracked: bool = False,
) -> Product:
    sku = sku.strip().upper()
    existing = session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.sku == sku)
    ).scalar_one_or_none()
    if existing:
        raise DuplicateSKUError(f"A product with SKU '{sku}' already exists.")

    product = Product(
        tenant_id=tenant_id,
        sku=sku,
        name=name.strip(),
        selling_price_santim=max(0, selling_price_santim),
        cost_price_santim=max(0, cost_price_santim),
        base_uom=base_uom.strip().lower() or "piece",
        category_id=category_id,
        default_supplier_id=default_supplier_id,
        barcode=barcode.strip() if barcode else None,
        description=description.strip() if description else None,
        min_stock_level=max(0, min_stock_level),
        max_stock_level=max(0, max_stock_level),
        is_batch_tracked=is_batch_tracked,
        is_active=True,
    )
    session.add(product)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="product.created",
        aggregate_type="product",
        aggregate_id=product.id,
        payload={
            "sku": sku,
            "name": name,
            "selling_price_santim": product.selling_price_santim,
            "cost_price_santim": product.cost_price_santim,
            "is_batch_tracked": is_batch_tracked,
        },
    )
    return product


def get_product(session: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Product | None:
    return session.execute(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.id == product_id,
            Product.is_active.is_(True),
        )
    ).scalar_one_or_none()


def get_product_by_sku(session: Session, tenant_id: uuid.UUID, sku: str) -> Product | None:
    return session.execute(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.sku == sku.strip().upper(),
            Product.is_active.is_(True),
        )
    ).scalar_one_or_none()


def get_product_by_barcode(session: Session, tenant_id: uuid.UUID, barcode: str) -> Product | None:
    return session.execute(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.barcode == barcode.strip(),
            Product.is_active.is_(True),
        )
    ).scalar_one_or_none()


def list_products(
    session: Session,
    tenant_id: uuid.UUID,
    category_id: uuid.UUID | None = None,
    search: str | None = None,
    active_only: bool = True,
    limit: int = 100,
    offset: int = 0,
) -> list[Product]:
    stmt = select(Product).where(Product.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(Product.is_active.is_(True))
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if search:
        s = f"%{search.strip()}%"
        stmt = stmt.where((Product.name.ilike(s)) | (Product.sku.ilike(s)) | (Product.barcode.ilike(s)))
    stmt = stmt.order_by(Product.name.asc()).limit(limit).offset(offset)
    return list(session.execute(stmt).scalars().all())


def add_uom_conversion(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    uom_name: str,
    multiplier_to_base: float | Decimal,
    barcode: str | None = None,
    selling_price_santim: int | None = None,
) -> ProductUOMConversion:
    conv = ProductUOMConversion(
        tenant_id=tenant_id,
        product_id=product_id,
        uom_name=uom_name.strip().lower(),
        multiplier_to_base=Decimal(str(multiplier_to_base)),
        barcode=barcode.strip() if barcode else None,
        selling_price_santim=selling_price_santim,
    )
    session.add(conv)
    session.flush()
    return conv


def convert_quantity(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    quantity: int,
    from_uom: str,
    to_uom: str,
) -> int:
    from_uom = from_uom.strip().lower()
    to_uom = to_uom.strip().lower()
    if from_uom == to_uom:
        return quantity

    product = get_product(session, tenant_id, product_id)
    if not product:
        raise ProductNotFoundError()

    base_uom = product.base_uom.lower()

    # Step 1: convert from_uom to base_uom
    if from_uom == base_uom:
        base_qty = Decimal(quantity)
    else:
        conv_from = session.execute(
            select(ProductUOMConversion).where(
                ProductUOMConversion.tenant_id == tenant_id,
                ProductUOMConversion.product_id == product_id,
                ProductUOMConversion.uom_name == from_uom,
            )
        ).scalar_one_or_none()
        if not conv_from:
            raise InvalidUOMError(f"No conversion found from '{from_uom}' for product '{product.sku}'")
        base_qty = Decimal(quantity) * conv_from.multiplier_to_base

    # Step 2: convert base_uom to to_uom
    if to_uom == base_uom:
        return int(round(base_qty))

    conv_to = session.execute(
        select(ProductUOMConversion).where(
            ProductUOMConversion.tenant_id == tenant_id,
            ProductUOMConversion.product_id == product_id,
            ProductUOMConversion.uom_name == to_uom,
        )
    ).scalar_one_or_none()
    if not conv_to:
        raise InvalidUOMError(f"No conversion found to '{to_uom}' for product '{product.sku}'")

    target_qty = base_qty / conv_to.multiplier_to_base
    return int(round(target_qty))


# ---------------------------------------------------------------------------
# Stock Levels & Batches
# ---------------------------------------------------------------------------
def get_or_create_stock_level(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    for_update: bool = False,
) -> StockLevel:
    stmt = select(StockLevel).where(
        StockLevel.tenant_id == tenant_id,
        StockLevel.warehouse_id == warehouse_id,
        StockLevel.product_id == product_id,
    )
    if for_update:
        stmt = stmt.with_for_update()

    sl = session.execute(stmt).scalar_one_or_none()
    if sl is None:
        sl = StockLevel(
            tenant_id=tenant_id,
            warehouse_id=warehouse_id,
            product_id=product_id,
            quantity_on_hand=0,
            quantity_reserved=0,
        )
        session.add(sl)
        session.flush()
        if for_update:
            sl = session.execute(
                select(StockLevel)
                .where(StockLevel.id == sl.id)
                .with_for_update()
            ).scalar_one()
    return sl


def get_total_stock_on_hand(
    session: Session,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
) -> int:
    total = session.execute(
        select(func.coalesce(func.sum(StockLevel.quantity_on_hand), 0)).where(
            StockLevel.tenant_id == tenant_id,
            StockLevel.product_id == product_id,
        )
    ).scalar_one()
    return int(total)


def get_fefo_batch_for_dispatch(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    required_quantity: int,
    allow_expired: bool = False,
) -> ProductBatch | None:
    """
    First-Expiry-First-Out (FEFO): Picks earliest expiring batch with remaining quantity.
    """
    stmt = (
        select(ProductBatch)
        .where(
            ProductBatch.tenant_id == tenant_id,
            ProductBatch.product_id == product_id,
            ProductBatch.remaining_quantity > 0,
            ProductBatch.is_quarantined.is_(False),
        )
        .order_by(
            ProductBatch.expiry_date.asc().nulls_last(),
            ProductBatch.created_at.asc(),
        )
        .with_for_update()
    )
    batches = session.execute(stmt).scalars().all()
    today = date.today()
    for batch in batches:
        if not allow_expired and batch.expiry_date and batch.expiry_date < today:
            continue
        return batch
    return None


# ---------------------------------------------------------------------------
# Double-Entry Ledger Movement Operations
# ---------------------------------------------------------------------------
def receive_stock(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    quantity: int,
    unit_cost_santim: int,
    batch_number: str | None = None,
    manufactured_date: date | None = None,
    expiry_date: date | None = None,
    supplier_id: uuid.UUID | None = None,
    reference_id: str | None = None,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> StockMovement:
    if quantity <= 0:
        raise ValueError("Receipt quantity must be strictly positive.")
    if unit_cost_santim < 0:
        raise ValueError("Unit cost cannot be negative.")

    # 1. Lock product row to serialize cost updates
    product = session.execute(
        select(Product)
        .where(Product.tenant_id == tenant_id, Product.id == product_id)
        .with_for_update()
    ).scalar_one_or_none()
    if not product:
        raise ProductNotFoundError()

    # 2. Lock warehouse stock level
    stock_level = get_or_create_stock_level(
        session,
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        for_update=True,
    )

    # 3. Handle batch tracking (create batch if batch_number, expiry_date, or batch-tracked flag is set)
    batch: ProductBatch | None = None
    if batch_number or expiry_date is not None or product.is_batch_tracked:
        b_num = (
            batch_number.strip().upper()
            if batch_number and batch_number.strip()
            else f"BATCH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        )
        batch = session.execute(
            select(ProductBatch).where(
                ProductBatch.tenant_id == tenant_id,
                ProductBatch.product_id == product_id,
                ProductBatch.batch_number == b_num,
            ).with_for_update()
        ).scalar_one_or_none()
        if batch is None:
            batch = ProductBatch(
                tenant_id=tenant_id,
                product_id=product_id,
                supplier_id=supplier_id,
                batch_number=b_num,
                manufactured_date=manufactured_date,
                expiry_date=expiry_date,
                initial_quantity=quantity,
                remaining_quantity=quantity,
                unit_cost_santim=unit_cost_santim,
            )
            session.add(batch)
            session.flush()
        else:
            batch.remaining_quantity += quantity
            batch.initial_quantity += quantity
            batch.unit_cost_santim = unit_cost_santim
            if expiry_date is not None and batch.expiry_date is None:
                batch.expiry_date = expiry_date

    # 4. Calculate Moving Weighted Average Cost (WAC) across all tenant inventory
    current_total_stock = get_total_stock_on_hand(session, tenant_id, product_id)
    new_cost_price = calculate_moving_average_cost(
        current_qty=current_total_stock,
        current_cost_santim=product.cost_price_santim,
        receipt_qty=quantity,
        receipt_cost_santim=unit_cost_santim,
    )
    product.cost_price_santim = new_cost_price
    product.updated_at = datetime.now(timezone.utc)

    # 5. Increment stock level
    stock_level.quantity_on_hand += quantity
    stock_level.updated_at = datetime.now(timezone.utc)

    # 6. Record append-only StockMovement
    movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.RECEIPT.value,
        product_id=product_id,
        batch_id=batch.id if batch else None,
        destination_warehouse_id=warehouse_id,
        quantity=quantity,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=quantity * unit_cost_santim,
        reference_type="PURCHASE_RECEIPT",
        reference_id=reference_id,
        reason=reason,
        actor_id=actor_id,
    )
    session.add(movement)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.received",
        aggregate_type="product",
        aggregate_id=product_id,
        payload={
            "warehouse_id": str(warehouse_id),
            "quantity": quantity,
            "unit_cost_santim": unit_cost_santim,
            "new_cost_price_santim": new_cost_price,
            "stock_on_hand": stock_level.quantity_on_hand,
            "movement_id": str(movement.id),
        },
        actor_id=actor_id,
    )
    return movement


def dispatch_stock(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    quantity: int,
    invoice_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> StockMovement:
    if quantity <= 0:
        raise ValueError("Dispatch quantity must be strictly positive.")

    product = session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise ProductNotFoundError()

    stock_level = get_or_create_stock_level(
        session,
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        for_update=True,
    )

    if stock_level.quantity_on_hand < quantity:
        raise InsufficientStockError(
            f"Insufficient stock for '{product.name}' in warehouse. "
            f"Requested: {quantity}, Available: {stock_level.quantity_on_hand}."
        )

    # Batch resolution
    batch: ProductBatch | None = None
    if batch_id:
        batch = session.execute(
            select(ProductBatch)
            .where(ProductBatch.tenant_id == tenant_id, ProductBatch.id == batch_id)
            .with_for_update()
        ).scalar_one_or_none()
        if not batch:
            raise BatchNotFoundError()
        if batch.expiry_date and batch.expiry_date < date.today():
            raise BatchExpiredError(f"Batch {batch.batch_number} expired on {batch.expiry_date}.")
        batch.remaining_quantity = max(0, batch.remaining_quantity - quantity)
    elif product.is_batch_tracked:
        batch = get_fefo_batch_for_dispatch(session, tenant_id=tenant_id, product_id=product_id, required_quantity=quantity)
        if batch:
            batch.remaining_quantity = max(0, batch.remaining_quantity - quantity)

    # Decrement on hand
    stock_level.quantity_on_hand -= quantity
    stock_level.updated_at = datetime.now(timezone.utc)

    # Frozen COGS at sale time
    unit_cost_santim = product.cost_price_santim
    total_cost_santim = quantity * unit_cost_santim

    movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.SALE_DISPATCH.value,
        product_id=product_id,
        batch_id=batch.id if batch else None,
        source_warehouse_id=warehouse_id,
        quantity=quantity,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=total_cost_santim,
        reference_type="INVOICE" if invoice_id else "DISPATCH",
        reference_id=str(invoice_id) if invoice_id else None,
        reason=reason,
        actor_id=actor_id,
    )
    session.add(movement)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.dispatched",
        aggregate_type="product",
        aggregate_id=product_id,
        payload={
            "warehouse_id": str(warehouse_id),
            "quantity": quantity,
            "unit_cost_santim": unit_cost_santim,
            "remaining_on_hand": stock_level.quantity_on_hand,
            "movement_id": str(movement.id),
        },
        actor_id=actor_id,
    )
    return movement


def transfer_stock(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    source_warehouse_id: uuid.UUID,
    dest_warehouse_id: uuid.UUID,
    quantity: int,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> tuple[StockMovement, StockMovement]:
    if quantity <= 0:
        raise ValueError("Transfer quantity must be strictly positive.")
    if source_warehouse_id == dest_warehouse_id:
        raise ValueError("Source and destination warehouses cannot be the same.")

    product = session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise ProductNotFoundError()

    # Deadlock prevention: sort warehouse UUIDs deterministically before acquiring locks
    sorted_wh_ids = sorted([source_warehouse_id, dest_warehouse_id])
    levels = {}
    for wh_id in sorted_wh_ids:
        levels[wh_id] = get_or_create_stock_level(
            session,
            tenant_id=tenant_id,
            warehouse_id=wh_id,
            product_id=product_id,
            for_update=True,
        )

    src_level = levels[source_warehouse_id]
    dest_level = levels[dest_warehouse_id]

    if src_level.quantity_on_hand < quantity:
        raise InsufficientStockError(
            f"Cannot transfer {quantity} units: source warehouse only has {src_level.quantity_on_hand} available."
        )

    src_level.quantity_on_hand -= quantity
    dest_level.quantity_on_hand += quantity
    src_level.updated_at = datetime.now(timezone.utc)
    dest_level.updated_at = datetime.now(timezone.utc)

    unit_cost_santim = product.cost_price_santim
    ref_id = f"TRF-{uuid.uuid4().hex[:12].upper()}"

    # Double entry: Outbound movement from source
    out_movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.TRANSFER_OUT.value,
        product_id=product_id,
        source_warehouse_id=source_warehouse_id,
        destination_warehouse_id=dest_warehouse_id,
        quantity=quantity,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=quantity * unit_cost_santim,
        reference_type="TRANSFER",
        reference_id=ref_id,
        reason=reason,
        actor_id=actor_id,
    )
    # Double entry: Inbound movement to destination
    in_movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.TRANSFER_IN.value,
        product_id=product_id,
        source_warehouse_id=source_warehouse_id,
        destination_warehouse_id=dest_warehouse_id,
        quantity=quantity,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=quantity * unit_cost_santim,
        reference_type="TRANSFER",
        reference_id=ref_id,
        reason=reason,
        actor_id=actor_id,
    )
    session.add(out_movement)
    session.add(in_movement)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.transferred",
        aggregate_type="product",
        aggregate_id=product_id,
        payload={
            "source_warehouse_id": str(source_warehouse_id),
            "dest_warehouse_id": str(dest_warehouse_id),
            "quantity": quantity,
            "transfer_ref": ref_id,
        },
        actor_id=actor_id,
    )
    return out_movement, in_movement


def adjust_stock(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    physical_quantity: int,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> StockMovement | None:
    if physical_quantity < 0:
        raise ValueError("Physical quantity count cannot be negative.")
    if not reason or not reason.strip():
        raise StockAdjustmentForbiddenError("Stock adjustment requires an explicit, audited reason.")

    product = session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise ProductNotFoundError()

    stock_level = get_or_create_stock_level(
        session,
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        for_update=True,
    )

    diff = physical_quantity - stock_level.quantity_on_hand
    if diff == 0:
        return None

    stock_level.quantity_on_hand = physical_quantity
    stock_level.updated_at = datetime.now(timezone.utc)

    unit_cost_santim = product.cost_price_santim
    qty = abs(diff)

    movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.ADJUSTMENT.value,
        product_id=product_id,
        source_warehouse_id=warehouse_id if diff < 0 else None,
        destination_warehouse_id=warehouse_id if diff > 0 else None,
        quantity=qty,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=qty * unit_cost_santim,
        reference_type="STOCK_AUDIT",
        reason=reason.strip(),
        actor_id=actor_id,
    )
    session.add(movement)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.adjusted",
        aggregate_type="product",
        aggregate_id=product_id,
        payload={
            "warehouse_id": str(warehouse_id),
            "physical_quantity": physical_quantity,
            "discrepancy": diff,
            "reason": reason,
        },
        actor_id=actor_id,
    )
    return movement


def record_damaged_stock(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    quantity: int,
    batch_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> StockMovement:
    if quantity <= 0:
        raise ValueError("Damaged stock quantity must be strictly positive.")
    if not reason or not reason.strip():
        raise StockAdjustmentForbiddenError("Recording damaged stock requires a descriptive reason.")

    product = session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise ProductNotFoundError()

    stock_level = get_or_create_stock_level(
        session,
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        for_update=True,
    )

    if stock_level.quantity_on_hand < quantity:
        raise InsufficientStockError(
            f"Cannot write off {quantity} units: only {stock_level.quantity_on_hand} on hand."
        )

    if batch_id:
        batch = session.execute(
            select(ProductBatch)
            .where(ProductBatch.tenant_id == tenant_id, ProductBatch.id == batch_id)
            .with_for_update()
        ).scalar_one_or_none()
        if batch:
            batch.remaining_quantity = max(0, batch.remaining_quantity - quantity)

    stock_level.quantity_on_hand -= quantity
    stock_level.updated_at = datetime.now(timezone.utc)

    unit_cost_santim = product.cost_price_santim
    movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.DAMAGE.value,
        product_id=product_id,
        batch_id=batch_id,
        source_warehouse_id=warehouse_id,
        quantity=quantity,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=quantity * unit_cost_santim,
        reference_type="DAMAGE_WRITE_OFF",
        reason=reason.strip(),
        actor_id=actor_id,
    )
    session.add(movement)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.damaged",
        aggregate_type="product",
        aggregate_id=product_id,
        payload={
            "warehouse_id": str(warehouse_id),
            "quantity": quantity,
            "loss_value_santim": quantity * unit_cost_santim,
            "reason": reason,
        },
        actor_id=actor_id,
    )
    return movement


def record_expired_stock(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    quantity: int,
    batch_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    reason: str | None = None,
) -> StockMovement:
    if quantity <= 0:
        raise ValueError("Expired stock quantity must be strictly positive.")

    product = session.execute(
        select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise ProductNotFoundError()

    stock_level = get_or_create_stock_level(
        session,
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        for_update=True,
    )

    if stock_level.quantity_on_hand < quantity:
        raise InsufficientStockError(
            f"Cannot write off {quantity} units: only {stock_level.quantity_on_hand} on hand."
        )

    if batch_id:
        batch = session.execute(
            select(ProductBatch)
            .where(ProductBatch.tenant_id == tenant_id, ProductBatch.id == batch_id)
            .with_for_update()
        ).scalar_one_or_none()
        if batch:
            batch.remaining_quantity = max(0, batch.remaining_quantity - quantity)
            batch.is_quarantined = True

    stock_level.quantity_on_hand -= quantity
    stock_level.updated_at = datetime.now(timezone.utc)

    unit_cost_santim = product.cost_price_santim
    movement = StockMovement(
        tenant_id=tenant_id,
        movement_type=StockMovementType.EXPIRY.value,
        product_id=product_id,
        batch_id=batch_id,
        source_warehouse_id=warehouse_id,
        quantity=quantity,
        unit_cost_santim=unit_cost_santim,
        total_cost_santim=quantity * unit_cost_santim,
        reference_type="EXPIRY_WRITE_OFF",
        reason=reason.strip() if reason else "Expired goods write-off",
        actor_id=actor_id,
    )
    session.add(movement)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.expired",
        aggregate_type="product",
        aggregate_id=product_id,
        payload={
            "warehouse_id": str(warehouse_id),
            "quantity": quantity,
            "loss_value_santim": quantity * unit_cost_santim,
        },
        actor_id=actor_id,
    )
    return movement


# ---------------------------------------------------------------------------
# Integrated Invoicing with Inventory Line Items & Automatic Dispatch
# ---------------------------------------------------------------------------
def create_invoice_with_items(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    retailer_id: uuid.UUID,
    invoice_number: str,
    items: list[dict],
    issued_date: date,
    due_date: date | None = None,
    warehouse_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
) -> Invoice:
    """
    [UNUSED IN PRODUCTION / TEST UTILITY ONLY]
    Creates a commercial invoice along with itemized product lines for test verification.
    NOTE: Not wired to production web, PWA, or Telegram routes.

    ARCHITECTURAL DIRECTIVE:
    Future itemized invoice support in production MUST NOT use this standalone function.
    Instead, future line-item support MUST extend `app.kernel.sales.record_credit_sale`
    so that invoice creation preserves all critical financial invariants:
      1. Canonical `invoice.created` event emission with sequence gap detection
      2. Strict `due_date >= issued_date` domain validation
      3. Void sale replacement (`replaces_invoice_id`) lifecycle rules
      4. Single authoritative invoice creation entrypoint across all channels
    """
    if not items:
        raise ValueError("Invoice must contain at least one line item.")

    # Calculate line items and total amount
    total_amount_santim = 0
    invoice_item_records: list[InvoiceItem] = []

    # First pass: validate products and calculate amounts
    for item in items:
        prod_id = item["product_id"]
        product = session.execute(
            select(Product).where(Product.tenant_id == tenant_id, Product.id == prod_id)
        ).scalar_one_or_none()
        if not product:
            raise ProductNotFoundError(f"Product {prod_id} not found.")

        qty = int(item["quantity"])
        if qty <= 0:
            raise ValueError(f"Quantity for product {product.name} must be positive.")

        unit_price = int(item.get("unit_price_santim", product.selling_price_santim))
        subtotal = qty * unit_price
        cogs = qty * product.cost_price_santim
        gross_profit = calculate_gross_profit(subtotal, cogs)
        total_amount_santim += subtotal

        inv_item = InvoiceItem(
            tenant_id=tenant_id,
            product_id=prod_id,
            batch_id=item.get("batch_id"),
            quantity=qty,
            uom=item.get("uom", product.base_uom),
            unit_price_santim=unit_price,
            unit_cost_santim=product.cost_price_santim,
            subtotal_santim=subtotal,
            gross_profit_santim=gross_profit,
        )
        invoice_item_records.append(inv_item)

    # Create Invoice header
    invoice = Invoice(
        tenant_id=tenant_id,
        invoice_number=invoice_number.strip(),
        retailer_id=retailer_id,
        amount_santim=total_amount_santim,
        issued_date=issued_date,
        due_date=due_date or issued_date,
        state=InvoiceState.OPEN,
        created_at=datetime.now(timezone.utc),
        created_by=actor_id,
    )
    session.add(invoice)
    session.flush()

    # Link items and optionally dispatch stock
    for inv_item in invoice_item_records:
        inv_item.invoice_id = invoice.id
        session.add(inv_item)

        if warehouse_id:
            dispatch_stock(
                session,
                tenant_id=tenant_id,
                product_id=inv_item.product_id,
                warehouse_id=warehouse_id,
                quantity=inv_item.quantity,
                invoice_id=invoice.id,
                batch_id=inv_item.batch_id,
                actor_id=actor_id,
                reason=f"Sale Invoice #{invoice.invoice_number}",
            )

    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="invoice.created_with_inventory",
        aggregate_type="invoice",
        aggregate_id=invoice.id,
        payload={
            "invoice_number": invoice.invoice_number,
            "total_amount_santim": total_amount_santim,
            "items_count": len(invoice_item_records),
            "dispatched_from_warehouse": str(warehouse_id) if warehouse_id else None,
        },
        actor_id=actor_id,
    )
    return invoice


# ---------------------------------------------------------------------------
# Purchase Orders
# ---------------------------------------------------------------------------
def create_purchase_order(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    supplier_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    order_number: str,
    items: list[dict],
    order_date: date | None = None,
    expected_delivery_date: date | None = None,
    notes: str | None = None,
    actor_id: uuid.UUID | None = None,
) -> PurchaseOrder:
    """Creates a purchase order and line items in DRAFT status."""
    if not items:
        raise ValueError("Purchase order must contain at least one line item.")

    total_amount_santim = 0
    po_item_records: list[PurchaseOrderItem] = []

    for item in items:
        prod_id = item["product_id"]
        qty = int(item["quantity_ordered"])
        if qty <= 0:
            raise ValueError("Quantity ordered must be positive.")
        unit_cost = int(item["unit_cost_santim"])
        if unit_cost < 0:
            raise ValueError("Unit cost must be non-negative.")
        subtotal = qty * unit_cost
        total_amount_santim += subtotal

        po_item = PurchaseOrderItem(
            tenant_id=tenant_id,
            product_id=prod_id,
            quantity_ordered=qty,
            quantity_received=0,
            unit_cost_santim=unit_cost,
            subtotal_santim=subtotal,
        )
        po_item_records.append(po_item)

    now = datetime.now(timezone.utc)
    po = PurchaseOrder(
        tenant_id=tenant_id,
        supplier_id=supplier_id,
        warehouse_id=warehouse_id,
        order_number=order_number.strip(),
        status=PurchaseOrderStatus.DRAFT.value,
        order_date=order_date or now.date(),
        expected_delivery_date=expected_delivery_date,
        total_amount_santim=total_amount_santim,
        notes=notes,
        created_by=actor_id,
        created_at=now,
        updated_at=now,
    )
    session.add(po)
    session.flush()

    for po_item in po_item_records:
        po_item.purchase_order_id = po.id
        session.add(po_item)

    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="purchase_order.created",
        aggregate_type="purchase_order",
        aggregate_id=po.id,
        payload={
            "order_number": po.order_number,
            "supplier_id": str(supplier_id),
            "warehouse_id": str(warehouse_id),
            "total_amount_santim": total_amount_santim,
            "items_count": len(po_item_records),
        },
        actor_id=actor_id,
    )
    return po


def receive_purchase_order_items(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    purchase_order_id: uuid.UUID,
    receipts: list[dict],
    actor_id: uuid.UUID | None = None,
) -> PurchaseOrder:
    """
    Receives quantities against a purchase order.
    Increases stock in the PO destination warehouse via receive_stock.
    Updates PO status: 'partially_received' or 'received'.
    """
    po = session.execute(
        select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant_id, PurchaseOrder.id == purchase_order_id)
    ).scalar_one_or_none()
    if not po:
        raise ValueError(f"Purchase order {purchase_order_id} not found.")

    po_items = session.execute(
        select(PurchaseOrderItem).where(
            PurchaseOrderItem.tenant_id == tenant_id,
            PurchaseOrderItem.purchase_order_id == purchase_order_id,
        )
    ).scalars().all()
    items_by_id = {item.id: item for item in po_items}
    items_by_prod = {item.product_id: item for item in po_items}

    for rec in receipts:
        po_item = None
        if "po_item_id" in rec:
            po_item = items_by_id.get(rec["po_item_id"])
        elif "product_id" in rec:
            po_item = items_by_prod.get(rec["product_id"])

        if not po_item:
            raise ValueError("No matching purchase order line item found for receipt.")

        qty_to_receive = int(rec["quantity_received"])
        if qty_to_receive <= 0:
            continue

        po_item.quantity_received += qty_to_receive

        receive_stock(
            session,
            tenant_id=tenant_id,
            product_id=po_item.product_id,
            warehouse_id=po.warehouse_id,
            quantity=qty_to_receive,
            unit_cost_santim=po_item.unit_cost_santim,
            batch_number=rec.get("batch_number"),
            expiry_date=rec.get("expiry_date"),
            supplier_id=po.supplier_id,
            actor_id=actor_id,
            reason=f"PO #{po.order_number} Receipt",
        )

    all_received = all(item.quantity_received >= item.quantity_ordered for item in po_items)
    any_received = any(item.quantity_received > 0 for item in po_items)

    if all_received:
        po.status = PurchaseOrderStatus.RECEIVED.value
    elif any_received:
        po.status = PurchaseOrderStatus.PARTIALLY_RECEIVED.value

    po.updated_at = datetime.now(timezone.utc)
    session.flush()

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="purchase_order.received",
        aggregate_type="purchase_order",
        aggregate_id=po.id,
        payload={
            "order_number": po.order_number,
            "status": po.status,
            "all_received": all_received,
        },
        actor_id=actor_id,
    )
    return po


# ---------------------------------------------------------------------------
# Module 006: Atomic Multi-Line Stock Receiving & Supplier Payables
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ReceiveBatchItemInput:
    product_id: uuid.UUID
    quantity: int
    unit_cost_santim: int
    batch_number: str | None = None
    expiry_date: date | None = None


@dataclass
class MarginCompressionWarning:
    product_id: uuid.UUID
    sku: str
    name: str
    selling_price_santim: int
    previous_cost_santim: int
    new_cost_santim: int
    margin_pct: float
    severity: str  # 'CRITICAL' | 'HIGH' | 'WARNING'
    recommended_selling_price_santim: int
    recommended_action: str


@dataclass
class ReceiveBatchLineResult:
    product_id: uuid.UUID
    sku: str
    name: str
    quantity: int
    unit_cost_santim: int
    previous_cost_santim: int
    new_cost_santim: int
    new_on_hand: int
    batch_number: str | None
    expiry_date: str | None
    movement_id: uuid.UUID
    margin_pct_after: float
    margin_compressed: bool


@dataclass
class StockBatchReceiveResult:
    receipt_id: uuid.UUID
    tenant_id: uuid.UUID
    warehouse_id: uuid.UUID
    supplier_id: uuid.UUID | None
    purchase_order_id: uuid.UUID | None
    payment_status: str
    evidence_level: str | None
    payment_reference: str | None
    total_cost_santim: int
    supplier_payable_santim: int
    items_count: int
    items: list[ReceiveBatchLineResult]
    margin_alerts_triggered: list[MarginCompressionWarning]
    received_at: datetime
    is_idempotent_replay: bool = False


def _recommended_price_for_margin(cost_santim: int, target_margin: float = 0.15) -> int:
    """Compute minimum integer santim selling price needed to restore healthy margin."""
    if cost_santim <= 0:
        return 0
    return int(math.ceil(cost_santim / (1.0 - target_margin)))


def _build_replay_batch_result(ev: Event) -> StockBatchReceiveResult:
    p = ev.payload or {}
    lines = [
        ReceiveBatchLineResult(
            product_id=uuid.UUID(it["product_id"]),
            sku=it["sku"],
            name=it["name"],
            quantity=int(it["quantity"]),
            unit_cost_santim=int(it["unit_cost_santim"]),
            previous_cost_santim=int(it["previous_cost_santim"]),
            new_cost_santim=int(it["new_cost_santim"]),
            new_on_hand=int(it["new_on_hand"]),
            batch_number=it.get("batch_number"),
            expiry_date=it.get("expiry_date"),
            movement_id=uuid.UUID(it["movement_id"]),
            margin_pct_after=float(it["margin_pct_after"]),
            margin_compressed=bool(it["margin_compressed"]),
        )
        for it in p.get("items", [])
    ]
    alerts = [
        MarginCompressionWarning(
            product_id=uuid.UUID(a["product_id"]),
            sku=a["sku"],
            name=a["name"],
            selling_price_santim=int(a["selling_price_santim"]),
            previous_cost_santim=int(a["previous_cost_santim"]),
            new_cost_santim=int(a["new_cost_santim"]),
            margin_pct=float(a["margin_pct"]),
            severity=a["severity"],
            recommended_selling_price_santim=int(a["recommended_selling_price_santim"]),
            recommended_action=a["recommended_action"],
        )
        for a in p.get("margin_alerts_triggered", [])
    ]
    return StockBatchReceiveResult(
        receipt_id=uuid.UUID(p["receipt_id"]),
        tenant_id=ev.tenant_id,
        warehouse_id=uuid.UUID(p["warehouse_id"]),
        supplier_id=uuid.UUID(p["supplier_id"]) if p.get("supplier_id") else None,
        purchase_order_id=uuid.UUID(p["purchase_order_id"]) if p.get("purchase_order_id") else None,
        payment_status=p["payment_status"],
        evidence_level=ev.evidence_level,
        payment_reference=p.get("payment_reference"),
        total_cost_santim=int(p["total_cost_santim"]),
        supplier_payable_santim=int(p.get("supplier_payable_santim", 0)),
        items_count=len(lines),
        items=lines,
        margin_alerts_triggered=alerts,
        received_at=ev.created_at,
        is_idempotent_replay=True,
    )


def receive_stock_batch(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID,
    user_role: str,
    idempotency_key: str,
    items: list[ReceiveBatchItemInput],
    warehouse_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    purchase_order_id: uuid.UUID | None = None,
    payment_status: str = "paid_cash",
    payment_reference: str | None = None,
    supplier_invoice_number: str | None = None,
    costing_method: str = "wac",
    notes: str | None = None,
) -> StockBatchReceiveResult:
    """
    Atomically receives a multi-line supplier stock delivery:
    - Enforces RBAC (Owners, Managers, Warehouse Managers, Storekeepers allowed; Cashiers 403).
    - Enforces PostgreSQL tenant RLS via set_tenant.
    - Deduplicates offline replays via client UUID idempotency_key on events.
    - Updates StockLevel, creates ProductBatch (if batch/expiry given), updates Product.cost_price_santim
      in integer santim, creates PurchaseOrder ledger when supplier is specified, and emits
      append-only inventory.stock_received event.
    """
    assert_stock_modify_role(user_role)
    set_tenant(session, tenant_id)

    clean_idemp = idempotency_key.strip()
    if not clean_idemp:
        raise ValueError("Idempotency key is required.")
    if not items:
        raise ValueError("At least one stock receiving line item is required.")

    clean_payment_status = payment_status.strip().lower()
    if clean_payment_status not in SUPPLIER_PAYMENT_STATUSES:
        raise ValueError(
            f"Unsupported supplier payment status '{payment_status}'. "
            f"Allowed: {sorted(SUPPLIER_PAYMENT_STATUSES)}."
        )

    clean_ref = payment_reference.strip() if payment_reference else None
    if clean_payment_status == "paid_transfer" and not clean_ref:
        raise ValueError("Digital payment reference (L2) is required when paymentStatus is 'paid_transfer'.")

    clean_costing = costing_method.strip().lower()
    if clean_costing not in ("wac", "latest"):
        raise ValueError("Costing method must be 'wac' or 'latest'.")

    # 1. Idempotency deduplication check via append-only events
    existing_events = session.execute(
        select(Event)
        .where(
            Event.tenant_id == tenant_id,
            Event.event_type == "inventory.stock_received",
        )
        .order_by(Event.created_at.desc())
    ).scalars().all()
    for ev in existing_events:
        if (ev.payload or {}).get("idempotency_key") == clean_idemp:
            return _build_replay_batch_result(ev)

    # 2. Resolve and verify warehouse belongs to this tenant
    warehouse: Warehouse | None = None
    if warehouse_id:
        warehouse = get_warehouse(session, tenant_id, warehouse_id)
        if not warehouse:
            raise WarehouseNotFoundError(f"Warehouse {warehouse_id} not found.")
    else:
        warehouse = get_primary_warehouse(session, tenant_id)
        if not warehouse:
            raise WarehouseNotFoundError("No active warehouse found for receiving stock.")

    # 3. Verify supplier (if provided) belongs to this tenant
    supplier: Supplier | None = None
    if supplier_id:
        supplier = session.execute(
            select(Supplier).where(
                Supplier.tenant_id == tenant_id,
                Supplier.id == supplier_id,
                Supplier.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if not supplier:
            raise SupplierNotFoundError(f"Supplier {supplier_id} not found.")

    # 4. Verify purchase order (if provided) belongs to this tenant
    po: PurchaseOrder | None = None
    if purchase_order_id:
        po = session.execute(
            select(PurchaseOrder)
            .where(
                PurchaseOrder.tenant_id == tenant_id,
                PurchaseOrder.id == purchase_order_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if not po:
            raise PurchaseOrderNotFoundError(f"Purchase order {purchase_order_id} not found.")
        if not supplier_id:
            supplier_id = po.supplier_id
            supplier = session.execute(
                select(Supplier).where(Supplier.tenant_id == tenant_id, Supplier.id == po.supplier_id)
            ).scalar_one_or_none()

    # 5. Pre-validate all line items atomically before mutating anything
    prevalidated_products: dict[uuid.UUID, Product] = {}
    total_cost_santim = 0
    for it in items:
        if it.quantity <= 0:
            raise ValueError(f"Receipt quantity must be strictly positive. Got {it.quantity}.")
        if it.unit_cost_santim < 0:
            raise ValueError("Unit cost cannot be negative.")
        prod = prevalidated_products.get(it.product_id) or get_product(session, tenant_id, it.product_id)
        if not prod:
            raise ProductNotFoundError(f"Product {it.product_id} not found.")
        prevalidated_products[it.product_id] = prod
        total_cost_santim += it.quantity * it.unit_cost_santim

    now_utc = datetime.now(timezone.utc)
    receipt_id = uuid.uuid4()

    # 6. Create or update PurchaseOrder record when supplier_id is present
    if po is None and supplier is not None:
        order_num = f"RCV-{now_utc.date():%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        po = PurchaseOrder(
            tenant_id=tenant_id,
            supplier_id=supplier.id,
            warehouse_id=warehouse.id,
            order_number=order_num,
            status=PurchaseOrderStatus.RECEIVED.value,
            order_date=now_utc.date(),
            expected_delivery_date=now_utc.date(),
            total_amount_santim=total_cost_santim,
            notes=(
                f"Payment: {clean_payment_status}"
                + (f" Ref: {clean_ref}" if clean_ref else "")
                + (f" Inv: {supplier_invoice_number}" if supplier_invoice_number else "")
                + (f" — {notes}" if notes else "")
            ),
            created_by=actor_id,
            created_at=now_utc,
            updated_at=now_utc,
        )
        session.add(po)
        session.flush()
        for it in items:
            session.add(
                PurchaseOrderItem(
                    tenant_id=tenant_id,
                    purchase_order_id=po.id,
                    product_id=it.product_id,
                    quantity_ordered=it.quantity,
                    quantity_received=it.quantity,
                    unit_cost_santim=it.unit_cost_santim,
                    subtotal_santim=it.quantity * it.unit_cost_santim,
                )
            )
        session.flush()
    elif po is not None:
        po_items = session.execute(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.tenant_id == tenant_id,
                PurchaseOrderItem.purchase_order_id == po.id,
            )
        ).scalars().all()
        by_prod = {item.product_id: item for item in po_items}
        for it in items:
            if it.product_id in by_prod:
                by_prod[it.product_id].quantity_received += it.quantity
            else:
                new_pi = PurchaseOrderItem(
                    tenant_id=tenant_id,
                    purchase_order_id=po.id,
                    product_id=it.product_id,
                    quantity_ordered=it.quantity,
                    quantity_received=it.quantity,
                    unit_cost_santim=it.unit_cost_santim,
                    subtotal_santim=it.quantity * it.unit_cost_santim,
                )
                session.add(new_pi)
                po_items.append(new_pi)
        all_rec = all(pi.quantity_received >= pi.quantity_ordered for pi in po_items)
        po.status = (
            PurchaseOrderStatus.RECEIVED.value if all_rec else PurchaseOrderStatus.PARTIALLY_RECEIVED.value
        )
        po.updated_at = now_utc
        session.flush()

    # 7. Process each line via receive_stock (locks product + stock_level, updates batch + WAC)
    line_results: list[ReceiveBatchLineResult] = []
    margin_alerts: list[MarginCompressionWarning] = []
    reason_text = notes.strip() if notes and notes.strip() else f"Batch delivery ({clean_payment_status})"
    if supplier_invoice_number:
        reason_text = f"{reason_text} [Supplier Inv: {supplier_invoice_number.strip()}]"

    for it in items:
        prod = prevalidated_products[it.product_id]
        prev_cost = prod.cost_price_santim

        mov = receive_stock(
            session,
            tenant_id=tenant_id,
            product_id=it.product_id,
            warehouse_id=warehouse.id,
            quantity=it.quantity,
            unit_cost_santim=it.unit_cost_santim,
            batch_number=it.batch_number,
            expiry_date=it.expiry_date,
            supplier_id=supplier.id if supplier else None,
            reference_id=clean_idemp[:64],
            actor_id=actor_id,
            reason=reason_text,
        )

        if clean_costing == "latest":
            prod.cost_price_santim = it.unit_cost_santim
            prod.updated_at = now_utc
            session.flush()

        new_cost = prod.cost_price_santim
        new_on_hand = get_total_stock_on_hand(session, tenant_id, prod.id)

        batch_num_used = None
        if mov.batch_id:
            b_row = session.execute(
                select(ProductBatch).where(ProductBatch.id == mov.batch_id)
            ).scalar_one_or_none()
            batch_num_used = b_row.batch_number if b_row else it.batch_number

        margin_pct_after = 0.0
        margin_compressed = False
        if prod.selling_price_santim > 0 and new_cost > 0:
            gp_unit = prod.selling_price_santim - new_cost
            margin_pct_after = calculate_gross_margin_percentage(prod.selling_price_santim, gp_unit)
            if margin_pct_after < MARGIN_COMPRESSION_THRESHOLD_PCT:
                margin_compressed = True
                sev = "CRITICAL" if margin_pct_after < 0 else ("HIGH" if margin_pct_after < 5.0 else "WARNING")
                rec_price = _recommended_price_for_margin(new_cost, 0.15)
                margin_alerts.append(
                    MarginCompressionWarning(
                        product_id=prod.id,
                        sku=prod.sku,
                        name=prod.name,
                        selling_price_santim=prod.selling_price_santim,
                        previous_cost_santim=prev_cost,
                        new_cost_santim=new_cost,
                        margin_pct=margin_pct_after,
                        severity=sev,
                        recommended_selling_price_santim=rec_price,
                        recommended_action=(
                            f"Cost updated to {new_cost / 100:.2f} ETB leaving {margin_pct_after}% margin "
                            f"(below 10%). Raise retail price from {prod.selling_price_santim / 100:.2f} ETB "
                            f"to {rec_price / 100:.2f} ETB for 15% margin."
                        ),
                    )
                )

        line_results.append(
            ReceiveBatchLineResult(
                product_id=prod.id,
                sku=prod.sku,
                name=prod.name,
                quantity=it.quantity,
                unit_cost_santim=it.unit_cost_santim,
                previous_cost_santim=prev_cost,
                new_cost_santim=new_cost,
                new_on_hand=new_on_hand,
                batch_number=batch_num_used,
                expiry_date=it.expiry_date.isoformat() if it.expiry_date else None,
                movement_id=mov.id,
                margin_pct_after=margin_pct_after,
                margin_compressed=margin_compressed,
            )
        )

    # 8. Evidence level & supplier payable
    evidence_enum: EvidenceLevel | None = None
    if clean_payment_status == "paid_transfer":
        evidence_enum = EvidenceLevel.L2
    elif clean_payment_status == "paid_cash":
        evidence_enum = EvidenceLevel.L3

    payable_santim = total_cost_santim if clean_payment_status == "supplier_credit" else 0

    # 9. Emit append-only inventory.stock_received event
    append_event(
        session,
        tenant_id=tenant_id,
        event_type="inventory.stock_received",
        aggregate_type="purchase_order" if po else "warehouse",
        aggregate_id=po.id if po else warehouse.id,
        actor_id=actor_id,
        evidence_level=evidence_enum,
        payload={
            "receipt_id": str(receipt_id),
            "idempotency_key": clean_idemp,
            "warehouse_id": str(warehouse.id),
            "supplier_id": str(supplier.id) if supplier else None,
            "purchase_order_id": str(po.id) if po else None,
            "payment_status": clean_payment_status,
            "payment_reference": clean_ref,
            "supplier_invoice_number": supplier_invoice_number,
            "total_cost_santim": total_cost_santim,
            "supplier_payable_santim": payable_santim,
            "items_count": len(line_results),
            "items": [
                {
                    "product_id": str(r.product_id),
                    "sku": r.sku,
                    "name": r.name,
                    "quantity": r.quantity,
                    "unit_cost_santim": r.unit_cost_santim,
                    "previous_cost_santim": r.previous_cost_santim,
                    "new_cost_santim": r.new_cost_santim,
                    "new_on_hand": r.new_on_hand,
                    "batch_number": r.batch_number,
                    "expiry_date": r.expiry_date,
                    "movement_id": str(r.movement_id),
                    "margin_pct_after": r.margin_pct_after,
                    "margin_compressed": r.margin_compressed,
                }
                for r in line_results
            ],
            "margin_alerts_triggered": [
                {
                    "product_id": str(a.product_id),
                    "sku": a.sku,
                    "name": a.name,
                    "selling_price_santim": a.selling_price_santim,
                    "previous_cost_santim": a.previous_cost_santim,
                    "new_cost_santim": a.new_cost_santim,
                    "margin_pct": a.margin_pct,
                    "severity": a.severity,
                    "recommended_selling_price_santim": a.recommended_selling_price_santim,
                    "recommended_action": a.recommended_action,
                }
                for a in margin_alerts
            ],
        },
    )

    return StockBatchReceiveResult(
        receipt_id=receipt_id,
        tenant_id=tenant_id,
        warehouse_id=warehouse.id,
        supplier_id=supplier.id if supplier else None,
        purchase_order_id=po.id if po else None,
        payment_status=clean_payment_status,
        evidence_level=evidence_enum.value if evidence_enum else None,
        payment_reference=clean_ref,
        total_cost_santim=total_cost_santim,
        supplier_payable_santim=payable_santim,
        items_count=len(line_results),
        items=line_results,
        margin_alerts_triggered=margin_alerts,
        received_at=now_utc,
        is_idempotent_replay=False,
    )


def get_supplier_payables_map(session: Session, tenant_id: uuid.UUID) -> dict[str, int]:
    """Read-only aggregation of tracked supplier credit payables from inventory.stock_received events."""
    events = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "inventory.stock_received",
        )
    ).scalars().all()
    payables: dict[str, int] = {}
    for ev in events:
        p = ev.payload or {}
        sup_id = p.get("supplier_id")
        payable = int(p.get("supplier_payable_santim", 0) or 0)
        if sup_id and payable > 0:
            payables[sup_id] = payables.get(sup_id, 0) + payable
    return payables
