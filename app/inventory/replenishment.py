"""
app/inventory/replenishment.py

Smart Replenishment, Reorder Optimization, Expiry & Batch Management.
Deterministic calculations based on supplier lead times, sales velocity, and safety stocks.
Physical audit reconciliation without accusatory language.
"""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory.service import adjust_stock, get_product
from app.kernel.models import (
    Invoice,
    InvoiceItem,
    Product,
    ProductBatch,
    ProductUOMConversion,
    StockLevel,
    Supplier,
    Warehouse,
)


def calculate_reorder_point(
    daily_velocity: float,
    lead_time_days: int,
    min_stock_level: int = 0,
    safety_buffer_days: int = 3,
) -> int:
    """
    Deterministic Reorder Point formula:
        ROP = (Daily Velocity * Lead Time Days) + Safety Stock
    where Safety Stock = max(min_stock_level, ceil(Daily Velocity * safety_buffer_days))
    """
    lead_demand = math.ceil(daily_velocity * max(1, lead_time_days))
    safety_stock = max(min_stock_level, math.ceil(daily_velocity * safety_buffer_days))
    return lead_demand + safety_stock


def generate_reorder_recommendations(
    session: Session,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID | None = None,
    velocity_days: int = 30,
) -> list[dict]:
    """
    Scans catalog and generates actionable purchase replenishment recommendations.
    Rounds up to packaging multiples if carton/box UOM conversion exists.
    """
    start_date = date.today() - timedelta(days=max(1, velocity_days))

    # 1. Fetch products with on hand stock and suppliers
    stmt = (
        select(
            Product.id,
            Product.sku,
            Product.name,
            Product.base_uom,
            Product.min_stock_level,
            Product.max_stock_level,
            Product.cost_price_santim,
            Product.default_supplier_id,
            Supplier.name.label("supplier_name"),
            Supplier.lead_time_days.label("supplier_lead_time"),
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("on_hand"),
        )
        .outerjoin(Supplier, Supplier.id == Product.default_supplier_id)
        .outerjoin(StockLevel, StockLevel.product_id == Product.id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
    )
    if warehouse_id:
        stmt = stmt.where((StockLevel.warehouse_id == warehouse_id) | (StockLevel.warehouse_id.is_(None)))
    stmt = stmt.group_by(Product.id, Supplier.id)
    products = session.execute(stmt).all()

    # 2. Sales velocity
    sales_q = session.execute(
        select(
            InvoiceItem.product_id,
            func.sum(InvoiceItem.quantity).label("units_sold"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(
            InvoiceItem.tenant_id == tenant_id,
            Invoice.issued_date >= start_date,
            Invoice.state != "void",
        )
        .group_by(InvoiceItem.product_id)
    ).all()
    sales_map = {row.product_id: int(row.units_sold) for row in sales_q}

    recommendations = []
    for p in products:
        on_hand = int(p.on_hand)
        units_sold = sales_map.get(p.id, 0)
        daily_velocity = round(units_sold / velocity_days, 2)
        lead_time = p.supplier_lead_time or 7
        rop = calculate_reorder_point(daily_velocity, lead_time, p.min_stock_level)

        if on_hand <= rop:
            # Need to reorder
            target_stock = p.max_stock_level if p.max_stock_level > rop else (rop * 2)
            raw_order_qty = max(1, target_stock - on_hand)

            # Check packaging conversion (e.g. carton of 24)
            pkg_conv = session.execute(
                select(ProductUOMConversion)
                .where(ProductUOMConversion.tenant_id == tenant_id, ProductUOMConversion.product_id == p.id)
                .order_by(ProductUOMConversion.multiplier_to_base.desc())
            ).scalars().first()

            if pkg_conv and float(pkg_conv.multiplier_to_base) > 1:
                mult = int(pkg_conv.multiplier_to_base)
                packages = math.ceil(raw_order_qty / mult)
                order_qty = packages * mult
                pkg_note = f"{packages} {pkg_conv.uom_name}s ({order_qty} {p.base_uom}s)"
            else:
                order_qty = raw_order_qty
                pkg_note = f"{order_qty} {p.base_uom}s"

            est_cost_santim = order_qty * p.cost_price_santim
            urgency = "CRITICAL" if on_hand == 0 else ("HIGH" if on_hand <= (rop // 2) else "NORMAL")

            recommendations.append({
                "product_id": str(p.id),
                "sku": p.sku,
                "name": p.name,
                "base_uom": p.base_uom,
                "supplier_id": str(p.default_supplier_id) if p.default_supplier_id else None,
                "supplier_name": p.supplier_name or "Unassigned Supplier",
                "on_hand": on_hand,
                "daily_velocity": daily_velocity,
                "lead_time_days": lead_time,
                "reorder_point": rop,
                "recommended_order_quantity": order_qty,
                "packaging_suggestion": pkg_note,
                "estimated_cost_santim": est_cost_santim,
                "urgency": urgency,
            })

    urgency_order = {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2}
    recommendations.sort(key=lambda x: (urgency_order.get(x["urgency"], 99), -x["estimated_cost_santim"]))
    return recommendations


def get_expiring_batches(
    session: Session,
    tenant_id: uuid.UUID,
    days_threshold: int = 90,
) -> list[dict]:
    """
    First-Expiry-First-Out (FEFO) monitor. Categorizes near-expiry stock:
    - EXPIRED: Past expiry date
    - CRITICAL: < 30 days
    - WARNING: 30 - 60 days
    - UPCOMING: 60 - 90 days
    """
    today = date.today()
    max_date = today + timedelta(days=days_threshold)

    batches = session.execute(
        select(
            ProductBatch.id,
            ProductBatch.batch_number,
            ProductBatch.expiry_date,
            ProductBatch.remaining_quantity,
            ProductBatch.unit_cost_santim,
            ProductBatch.is_quarantined,
            Product.id.label("product_id"),
            Product.sku,
            Product.name.label("product_name"),
            Product.base_uom,
        )
        .join(Product, Product.id == ProductBatch.product_id)
        .where(
            ProductBatch.tenant_id == tenant_id,
            ProductBatch.remaining_quantity > 0,
            ProductBatch.expiry_date.isnot(None),
            ProductBatch.expiry_date <= max_date,
        )
        .order_by(ProductBatch.expiry_date.asc())
    ).all()

    results = []
    for b in batches:
        days_left = (b.expiry_date - today).days
        if days_left < 0:
            status = "EXPIRED"
            urgency = "CRITICAL"
        elif days_left <= 30:
            status = "CRITICAL"
            urgency = "CRITICAL"
        elif days_left <= 60:
            status = "WARNING"
            urgency = "HIGH"
        else:
            status = "UPCOMING"
            urgency = "NORMAL"

        at_risk_value_santim = b.remaining_quantity * b.unit_cost_santim
        results.append({
            "batch_id": str(b.id),
            "batch_number": b.batch_number,
            "product_id": str(b.product_id),
            "sku": b.sku,
            "product_name": b.product_name,
            "base_uom": b.base_uom,
            "expiry_date": b.expiry_date.isoformat(),
            "days_remaining": days_left,
            "remaining_quantity": b.remaining_quantity,
            "unit_cost_santim": b.unit_cost_santim,
            "at_risk_value_santim": at_risk_value_santim,
            "status": status,
            "urgency": urgency,
            "is_quarantined": b.is_quarantined,
        })
    return results


def audit_physical_count(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    count_records: list[dict],
    actor_id: uuid.UUID | None = None,
    auto_adjust: bool = False,
    audit_notes: str = "Physical stock count reconciliation",
) -> dict:
    """
    Audits physical stock count against current system records.
    Calculates discrepancies and financial loss/surplus in Santim.
    Maintains professional, non-accusatory terminology.
    """
    items_summary = []
    total_shortage_units = 0
    total_surplus_units = 0
    total_shortage_value_santim = 0
    total_surplus_value_santim = 0

    for item in count_records:
        product_id = item["product_id"]
        physical_qty = int(item["physical_quantity"])

        product = session.execute(
            select(Product).where(Product.tenant_id == tenant_id, Product.id == product_id)
        ).scalar_one_or_none()
        if not product:
            continue

        stock_level = session.execute(
            select(StockLevel).where(
                StockLevel.tenant_id == tenant_id,
                StockLevel.warehouse_id == warehouse_id,
                StockLevel.product_id == product_id,
            )
        ).scalar_one_or_none()

        system_qty = stock_level.quantity_on_hand if stock_level else 0
        diff = physical_qty - system_qty
        diff_value_santim = abs(diff) * product.cost_price_santim

        if diff < 0:
            total_shortage_units += abs(diff)
            total_shortage_value_santim += diff_value_santim
            status = "SHORTAGE"
        elif diff > 0:
            total_surplus_units += diff
            total_surplus_value_santim += diff_value_santim
            status = "SURPLUS"
        else:
            status = "MATCH"

        # Auto-adjust if requested
        if auto_adjust and diff != 0:
            adjust_stock(
                session,
                tenant_id=tenant_id,
                product_id=product_id,
                warehouse_id=warehouse_id,
                physical_quantity=physical_qty,
                actor_id=actor_id,
                reason=f"{audit_notes}: {status.lower()} of {abs(diff)} units",
            )

        items_summary.append({
            "product_id": str(product.id),
            "sku": product.sku,
            "product_name": product.name,
            "system_quantity": system_qty,
            "physical_quantity": physical_qty,
            "discrepancy_quantity": diff,
            "unit_cost_santim": product.cost_price_santim,
            "discrepancy_value_santim": diff_value_santim,
            "status": status,
        })

    return {
        "warehouse_id": str(warehouse_id),
        "audit_date": date.today().isoformat(),
        "total_items_audited": len(count_records),
        "total_shortage_units": total_shortage_units,
        "total_shortage_value_santim": total_shortage_value_santim,
        "total_surplus_units": total_surplus_units,
        "total_surplus_value_santim": total_surplus_value_santim,
        "net_discrepancy_value_santim": total_surplus_value_santim - total_shortage_value_santim,
        "items": items_summary,
    }
