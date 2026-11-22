import re
import shutil

models_path = r"C:\Users\Noha\Downloads\daily-close\app\kernel\models.py"
models_sync_path = r"c:\Users\Noha\Downloads\EALL-Automator\daily-close-backend\app\kernel\models.py"

with open(models_path, "r", encoding="utf-8") as f:
    content = f.read()

# 1. Add Numeric to imports if not present
if "Numeric," not in content:
    content = content.replace("Integer,\n", "Integer,\n    Numeric,\n")

# 2. Add items relationship to Invoice class if not present
if 'items: Mapped[list["InvoiceItem"]]' not in content:
    target = """    payment_matches: Mapped[list["PaymentMatch"]] = relationship(
        back_populates="invoice"
    )"""
    replacement = """    payment_matches: Mapped[list["PaymentMatch"]] = relationship(
        back_populates="invoice"
    )
    items: Mapped[list["InvoiceItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )"""
    if target in content:
        content = content.replace(target, replacement)
    else:
        print("Warning: target for Invoice.items not found exactly")

# 3. Add inventory models at the end if not present
inventory_models = """

# ---------------------------------------------------------------------------
# warehouses
# ---------------------------------------------------------------------------
class Warehouse(Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_warehouses_tenant_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


# ---------------------------------------------------------------------------
# product_categories
# ---------------------------------------------------------------------------
class ProductCategory(Base):
    __tablename__ = "product_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_product_categories_tenant_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


# ---------------------------------------------------------------------------
# suppliers
# ---------------------------------------------------------------------------
class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_suppliers_tenant_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    tin_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


# ---------------------------------------------------------------------------
# products
# ---------------------------------------------------------------------------
class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        Index("ix_products_tenant_barcode", "tenant_id", "barcode"),
        CheckConstraint("selling_price_santim >= 0", name="chk_product_selling_price_positive"),
        CheckConstraint("cost_price_santim >= 0", name="chk_product_cost_price_positive"),
        CheckConstraint("min_stock_level >= 0", name="chk_product_min_stock_positive"),
        CheckConstraint("max_stock_level >= 0", name="chk_product_max_stock_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    default_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    base_uom: Mapped[str] = mapped_column(String(32), nullable=False, default="piece")
    selling_price_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cost_price_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    min_stock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_stock_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_batch_tracked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    category: Mapped["ProductCategory | None"] = relationship("ProductCategory")
    default_supplier: Mapped["Supplier | None"] = relationship("Supplier")
    uom_conversions: Mapped[list["ProductUOMConversion"]] = relationship(
        "ProductUOMConversion", back_populates="product", cascade="all, delete-orphan"
    )
    stock_levels: Mapped[list["StockLevel"]] = relationship(
        "StockLevel", back_populates="product", cascade="all, delete-orphan"
    )


# ---------------------------------------------------------------------------
# product_uom_conversions
# ---------------------------------------------------------------------------
class ProductUOMConversion(Base):
    __tablename__ = "product_uom_conversions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", "uom_name", name="uq_uom_conversions_tenant_prod_uom"),
        CheckConstraint("multiplier_to_base > 0", name="chk_uom_conversion_multiplier_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uom_name: Mapped[str] = mapped_column(String(32), nullable=False)
    multiplier_to_base: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    selling_price_santim: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    product: Mapped["Product"] = relationship("Product", back_populates="uom_conversions")


# ---------------------------------------------------------------------------
# product_batches
# ---------------------------------------------------------------------------
class ProductBatch(Base):
    __tablename__ = "product_batches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", "batch_number", name="uq_batches_tenant_prod_batch"),
        Index("ix_batches_lookup", "tenant_id", "product_id", "expiry_date"),
        CheckConstraint("initial_quantity >= 0", name="chk_batch_initial_qty_non_negative"),
        CheckConstraint("remaining_quantity >= 0", name="chk_batch_remaining_qty_non_negative"),
        CheckConstraint("unit_cost_santim >= 0", name="chk_batch_unit_cost_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    manufactured_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    initial_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    remaining_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_cost_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    is_quarantined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    product: Mapped["Product"] = relationship("Product")
    supplier: Mapped["Supplier | None"] = relationship("Supplier")


# ---------------------------------------------------------------------------
# stock_levels
# ---------------------------------------------------------------------------
class StockLevel(Base):
    __tablename__ = "stock_levels"
    __table_args__ = (
        UniqueConstraint("tenant_id", "warehouse_id", "product_id", name="uq_stock_levels_tenant_wh_prod"),
        CheckConstraint("quantity_on_hand >= 0", name="chk_stock_on_hand_non_negative"),
        CheckConstraint("quantity_reserved >= 0", name="chk_stock_reserved_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    warehouse: Mapped["Warehouse"] = relationship("Warehouse")
    product: Mapped["Product"] = relationship("Product", back_populates="stock_levels")


# ---------------------------------------------------------------------------
# stock_movements (immutable append-only inventory ledger)
# ---------------------------------------------------------------------------
class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("ix_stock_movements_prod_time", "tenant_id", "product_id", "created_at"),
        Index("ix_stock_movements_ref", "tenant_id", "reference_type", "reference_id"),
        CheckConstraint("quantity > 0", name="chk_stock_movement_qty_positive"),
        CheckConstraint("unit_cost_santim >= 0", name="chk_stock_movement_cost_non_negative"),
        CheckConstraint("total_cost_santim >= 0", name="chk_stock_movement_total_cost_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    destination_warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_cost_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reference_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    product: Mapped["Product"] = relationship("Product")
    batch: Mapped["ProductBatch | None"] = relationship("ProductBatch")
    source_warehouse: Mapped["Warehouse | None"] = relationship(
        "Warehouse", foreign_keys=[source_warehouse_id]
    )
    destination_warehouse: Mapped["Warehouse | None"] = relationship(
        "Warehouse", foreign_keys=[destination_warehouse_id]
    )
    actor: Mapped["User | None"] = relationship("User")


# ---------------------------------------------------------------------------
# invoice_items
# ---------------------------------------------------------------------------
class InvoiceItem(Base):
    __tablename__ = "invoice_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_invoice_item_qty_positive"),
        CheckConstraint("unit_price_santim >= 0", name="chk_invoice_item_price_positive"),
        CheckConstraint("subtotal_santim >= 0", name="chk_invoice_item_subtotal_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    uom: Mapped[str] = mapped_column(String(32), nullable=False, default="piece")
    unit_price_santim: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_cost_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    subtotal_santim: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gross_profit_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="items")
    product: Mapped["Product"] = relationship("Product")
    batch: Mapped["ProductBatch | None"] = relationship("ProductBatch")


# ---------------------------------------------------------------------------
# purchase_orders
# ---------------------------------------------------------------------------
class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_number", name="uq_purchase_orders_tenant_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    order_number: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_amount_santim: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    supplier: Mapped["Supplier"] = relationship("Supplier")
    warehouse: Mapped["Warehouse"] = relationship("Warehouse")
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        "PurchaseOrderItem", back_populates="purchase_order", cascade="all, delete-orphan"
    )


# ---------------------------------------------------------------------------
# purchase_order_items
# ---------------------------------------------------------------------------
class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        CheckConstraint("quantity_ordered > 0", name="chk_po_item_qty_ordered_positive"),
        CheckConstraint("quantity_received >= 0", name="chk_po_item_qty_received_non_negative"),
        CheckConstraint("unit_cost_santim >= 0", name="chk_po_item_cost_positive"),
        CheckConstraint("subtotal_santim >= 0", name="chk_po_item_subtotal_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity_ordered: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_cost_santim: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subtotal_santim: Mapped[int] = mapped_column(BigInteger, nullable=False)

    purchase_order: Mapped["PurchaseOrder"] = relationship("PurchaseOrder", back_populates="items")
    product: Mapped["Product"] = relationship("Product")
"""

if "class Warehouse(Base):" not in content:
    content += inventory_models

with open(models_path, "w", encoding="utf-8") as f:
    f.write(content)

with open(models_sync_path, "w", encoding="utf-8") as f:
    f.write(content)

print("Updated models.py in both repositories successfully.")
