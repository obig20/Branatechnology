"""
0012_inventory_foundation

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-21 19:30:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # 1. warehouses
    op.create_table(
        "warehouses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("location", sa.String(255), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "code", name="uq_warehouses_tenant_code"),
    )
    op.create_index("ix_warehouses_tenant_id", "warehouses", ["tenant_id"])

    # 2. product_categories
    op.create_table(
        "product_categories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("code", sa.String(32), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "name", name="uq_product_categories_tenant_name"),
    )
    op.create_index("ix_product_categories_tenant_id", "product_categories", ["tenant_id"])

    # 3. suppliers
    op.create_table(
        "suppliers",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("tin_number", sa.String(32), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default=sa.text("7")),
        sa.Column("payment_terms_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "name", name="uq_suppliers_tenant_name"),
    )
    op.create_index("ix_suppliers_tenant_id", "suppliers", ["tenant_id"])

    # 4. products
    op.create_table(
        "products",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("product_categories.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "default_supplier_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("suppliers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("barcode", sa.String(64), nullable=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("base_uom", sa.String(32), nullable=False, server_default="piece"),
        sa.Column("selling_price_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("cost_price_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("min_stock_level", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_stock_level", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_batch_tracked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        sa.CheckConstraint("selling_price_santim >= 0", name="chk_product_selling_price_positive"),
        sa.CheckConstraint("cost_price_santim >= 0", name="chk_product_cost_price_positive"),
        sa.CheckConstraint("min_stock_level >= 0", name="chk_product_min_stock_positive"),
        sa.CheckConstraint("max_stock_level >= 0", name="chk_product_max_stock_positive"),
    )
    op.create_index("ix_products_tenant_id", "products", ["tenant_id"])
    op.create_index("ix_products_category_id", "products", ["category_id"])
    op.create_index("ix_products_supplier_id", "products", ["default_supplier_id"])
    op.create_index("ix_products_tenant_barcode", "products", ["tenant_id", "barcode"])

    # 5. product_uom_conversions
    op.create_table(
        "product_uom_conversions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("uom_name", sa.String(32), nullable=False),
        sa.Column("multiplier_to_base", sa.Numeric(12, 4), nullable=False),
        sa.Column("barcode", sa.String(64), nullable=True),
        sa.Column("selling_price_santim", sa.BigInteger(), nullable=True),
        sa.UniqueConstraint("tenant_id", "product_id", "uom_name", name="uq_uom_conversions_tenant_prod_uom"),
        sa.CheckConstraint("multiplier_to_base > 0", name="chk_uom_conversion_multiplier_positive"),
    )
    op.create_index("ix_product_uom_conversions_tenant_id", "product_uom_conversions", ["tenant_id"])
    op.create_index("ix_product_uom_conversions_product_id", "product_uom_conversions", ["product_id"])

    # 6. product_batches
    op.create_table(
        "product_batches",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "supplier_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("suppliers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("batch_number", sa.String(64), nullable=False),
        sa.Column("manufactured_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("initial_quantity", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("remaining_quantity", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("unit_cost_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_quarantined", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "product_id", "batch_number", name="uq_batches_tenant_prod_batch"),
        sa.CheckConstraint("initial_quantity >= 0", name="chk_batch_initial_qty_non_negative"),
        sa.CheckConstraint("remaining_quantity >= 0", name="chk_batch_remaining_qty_non_negative"),
        sa.CheckConstraint("unit_cost_santim >= 0", name="chk_batch_unit_cost_non_negative"),
    )
    op.create_index("ix_product_batches_tenant_id", "product_batches", ["tenant_id"])
    op.create_index("ix_batches_lookup", "product_batches", ["tenant_id", "product_id", "expiry_date"])

    # 7. stock_levels
    op.create_table(
        "stock_levels",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("quantity_on_hand", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("quantity_reserved", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "warehouse_id", "product_id", name="uq_stock_levels_tenant_wh_prod"),
        sa.CheckConstraint("quantity_on_hand >= 0", name="chk_stock_on_hand_non_negative"),
        sa.CheckConstraint("quantity_reserved >= 0", name="chk_stock_reserved_non_negative"),
    )
    op.create_index("ix_stock_levels_tenant_id", "stock_levels", ["tenant_id"])
    op.create_index("ix_stock_levels_product_id", "stock_levels", ["product_id"])

    # 8. stock_movements (immutable append-only ledger)
    op.create_table(
        "stock_movements",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("movement_type", sa.String(32), nullable=False),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("product_batches.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "destination_warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_cost_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("reference_type", sa.String(32), nullable=True),
        sa.Column("reference_id", sa.String(64), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("quantity > 0", name="chk_stock_movement_qty_positive"),
        sa.CheckConstraint("unit_cost_santim >= 0", name="chk_stock_movement_cost_non_negative"),
        sa.CheckConstraint("total_cost_santim >= 0", name="chk_stock_movement_total_cost_non_negative"),
    )
    op.create_index("ix_stock_movements_tenant_id", "stock_movements", ["tenant_id"])
    op.create_index("ix_stock_movements_prod_time", "stock_movements", ["tenant_id", "product_id", "created_at"])
    op.create_index("ix_stock_movements_ref", "stock_movements", ["tenant_id", "reference_type", "reference_id"])

    # 9. invoice_items
    op.create_table(
        "invoice_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("product_batches.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("uom", sa.String(32), nullable=False, server_default="piece"),
        sa.Column("unit_price_santim", sa.BigInteger(), nullable=False),
        sa.Column("unit_cost_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("subtotal_santim", sa.BigInteger(), nullable=False),
        sa.Column("gross_profit_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.CheckConstraint("quantity > 0", name="chk_invoice_item_qty_positive"),
        sa.CheckConstraint("unit_price_santim >= 0", name="chk_invoice_item_price_positive"),
        sa.CheckConstraint("subtotal_santim >= 0", name="chk_invoice_item_subtotal_positive"),
    )
    op.create_index("ix_invoice_items_tenant_id", "invoice_items", ["tenant_id"])
    op.create_index("ix_invoice_items_invoice_id", "invoice_items", ["invoice_id"])

    # 10. purchase_orders
    op.create_table(
        "purchase_orders",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "supplier_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("suppliers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("order_number", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("expected_delivery_date", sa.Date(), nullable=True),
        sa.Column("total_amount_santim", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "order_number", name="uq_purchase_orders_tenant_number"),
    )
    op.create_index("ix_purchase_orders_tenant_id", "purchase_orders", ["tenant_id"])

    # 11. purchase_order_items
    op.create_table(
        "purchase_order_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "purchase_order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity_ordered", sa.Integer(), nullable=False),
        sa.Column("quantity_received", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("unit_cost_santim", sa.BigInteger(), nullable=False),
        sa.Column("subtotal_santim", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("quantity_ordered > 0", name="chk_po_item_qty_ordered_positive"),
        sa.CheckConstraint("quantity_received >= 0", name="chk_po_item_qty_received_non_negative"),
        sa.CheckConstraint("unit_cost_santim >= 0", name="chk_po_item_cost_positive"),
        sa.CheckConstraint("subtotal_santim >= 0", name="chk_po_item_subtotal_positive"),
    )
    op.create_index("ix_purchase_order_items_tenant_id", "purchase_order_items", ["tenant_id"])
    op.create_index("ix_purchase_order_items_order_id", "purchase_order_items", ["purchase_order_id"])

    # 12. Row Level Security & Permissions
    if conn.dialect.name == "postgresql":
        read_write_tables = [
            "warehouses",
            "product_categories",
            "suppliers",
            "products",
            "product_uom_conversions",
            "product_batches",
            "stock_levels",
            "invoice_items",
            "purchase_orders",
            "purchase_order_items",
        ]
        for tbl in read_write_tables:
            conn.execute(sa.text(f"""
                ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;
                ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;

                CREATE POLICY {tbl}_isolation ON {tbl}
                    FOR ALL
                    USING (
                        tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
                    )
                    WITH CHECK (
                        tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
                    );

                DO $$
                BEGIN
                    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'app') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO app;
                    END IF;
                    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'backup_role') THEN
                        GRANT SELECT ON {tbl} TO backup_role;
                    END IF;
                END
                $$;
            """))

        # Append-only stock_movements ledger (NO UPDATE, NO DELETE granted)
        conn.execute(sa.text("""
            ALTER TABLE stock_movements ENABLE ROW LEVEL SECURITY;
            ALTER TABLE stock_movements FORCE ROW LEVEL SECURITY;

            CREATE POLICY stock_movements_isolation ON stock_movements
                FOR ALL
                USING (
                    tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
                )
                WITH CHECK (
                    tenant_id = NULLIF(current_setting('app.current_tenant', true), '')::uuid
                );

            DO $$
            BEGIN
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'app') THEN
                    GRANT SELECT, INSERT ON stock_movements TO app;
                END IF;
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'backup_role') THEN
                    GRANT SELECT ON stock_movements TO backup_role;
                END IF;
            END
            $$;
        """))


def downgrade() -> None:
    conn = op.get_bind()

    all_tables = [
        "purchase_order_items",
        "purchase_orders",
        "invoice_items",
        "stock_movements",
        "stock_levels",
        "product_batches",
        "product_uom_conversions",
        "products",
        "suppliers",
        "product_categories",
        "warehouses",
    ]

    if conn.dialect.name == "postgresql":
        for tbl in all_tables:
            conn.execute(sa.text(f"DROP POLICY IF EXISTS {tbl}_isolation ON {tbl};"))

    for tbl in all_tables:
        op.drop_table(tbl)
