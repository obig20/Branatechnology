"""
app/inventory/analytics.py

Business Intelligence & Financial Analytics Engine for Ethiopian Businesses.
Deterministic, mathematically sound algorithms (Moving Average Cost, COGS, Sales Velocity, DIR).
All monetary metrics stored and computed in integer Santim (Rule 1).
"""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory.costing import calculate_gross_margin_percentage, calculate_gross_profit
from app.kernel.enums import StockMovementType
from app.kernel.models import (
    Event,
    Invoice,
    InvoiceItem,
    Product,
    ProductBatch,
    ProductCategory,
    StockLevel,
    StockMovement,
    Supplier,
)
from app.kernel.tenant import set_tenant


def get_inventory_dashboard_kpis(
    session: Session,
    tenant_id: uuid.UUID,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    """
    Computes top-level financial KPIs for the Business Control Dashboard.
    Strictly distinguishes between Gross Profit and Net Profit.
    """
    now = datetime.now(timezone.utc)
    if not start_date:
        start_date = (now - timedelta(days=30)).date()
    if not end_date:
        end_date = now.date()

    # 1. Total Stock on Hand & Valuations
    stock_levels_q = session.execute(
        select(
            Product.id,
            Product.cost_price_santim,
            Product.selling_price_santim,
            Product.min_stock_level,
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("total_on_hand"),
        )
        .join(StockLevel, StockLevel.product_id == Product.id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id, Product.cost_price_santim, Product.selling_price_santim, Product.min_stock_level)
    ).all()

    total_stock_value_cost_santim = 0
    total_stock_value_retail_santim = 0
    total_units_on_hand = 0
    low_stock_sku_count = 0

    for row in stock_levels_q:
        qty = row.total_on_hand
        cost = row.cost_price_santim
        price = row.selling_price_santim
        total_units_on_hand += qty
        total_stock_value_cost_santim += qty * cost
        total_stock_value_retail_santim += qty * price
        if qty <= row.min_stock_level and row.min_stock_level > 0:
            low_stock_sku_count += 1

    # Active SKUs
    active_skus_count = session.execute(
        select(func.count(Product.id)).where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
    ).scalar_one()

    # 2. Sales Revenue, COGS, and Gross Profit for period
    start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(end_date, datetime.max.time(), tzinfo=timezone.utc)

    sales_q = session.execute(
        select(
            func.coalesce(func.sum(InvoiceItem.subtotal_santim), 0).label("revenue"),
            func.coalesce(func.sum(InvoiceItem.quantity * InvoiceItem.unit_cost_santim), 0).label("cogs"),
            func.coalesce(func.sum(InvoiceItem.gross_profit_santim), 0).label("gross_profit"),
            func.coalesce(func.sum(InvoiceItem.quantity), 0).label("units_sold"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(
            InvoiceItem.tenant_id == tenant_id,
            Invoice.issued_date >= start_date,
            Invoice.issued_date <= end_date,
            Invoice.state != "void",
        )
    ).one()

    revenue_santim = int(sales_q.revenue)
    cogs_santim = int(sales_q.cogs)
    gross_profit_santim = int(sales_q.gross_profit)
    units_sold = int(sales_q.units_sold)
    gross_margin_pct = calculate_gross_margin_percentage(revenue_santim, gross_profit_santim)

    # 3. Inventory losses (damaged and expired stock in period)
    loss_q = session.execute(
        select(
            func.coalesce(func.sum(StockMovement.total_cost_santim), 0).label("total_loss"),
            func.coalesce(func.sum(StockMovement.quantity), 0).label("loss_units"),
        ).where(
            StockMovement.tenant_id == tenant_id,
            StockMovement.created_at >= start_dt,
            StockMovement.created_at <= end_dt,
            StockMovement.movement_type.in_([StockMovementType.DAMAGE.value, StockMovementType.EXPIRY.value]),
        )
    ).one()

    total_loss_santim = int(loss_q.total_loss)
    loss_units = int(loss_q.loss_units)

    # 4. Near-expiry batches count (< 30 days)
    today = date.today()
    exp_threshold = today + timedelta(days=30)
    near_expiry_count = session.execute(
        select(func.count(ProductBatch.id)).where(
            ProductBatch.tenant_id == tenant_id,
            ProductBatch.remaining_quantity > 0,
            ProductBatch.expiry_date.isnot(None),
            ProductBatch.expiry_date <= exp_threshold,
            ProductBatch.is_quarantined.is_(False),
        )
    ).scalar_one()

    return {
        "period_start": start_date.isoformat(),
        "period_end": end_date.isoformat(),
        "active_skus_count": active_skus_count,
        "total_units_on_hand": total_units_on_hand,
        "total_stock_value_cost_santim": total_stock_value_cost_santim,
        "total_stock_value_retail_santim": total_stock_value_retail_santim,
        "potential_retail_margin_santim": total_stock_value_retail_santim - total_stock_value_cost_santim,
        "period_units_sold": units_sold,
        "period_revenue_santim": revenue_santim,
        "period_cogs_santim": cogs_santim,
        "period_gross_profit_santim": gross_profit_santim,
        "period_gross_margin_percentage": gross_margin_pct,
        "period_loss_cost_santim": total_loss_santim,
        "period_loss_units": loss_units,
        "low_stock_sku_count": low_stock_sku_count,
        "near_expiry_batches_count": near_expiry_count,
    }


def get_product_profitability(
    session: Session,
    tenant_id: uuid.UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 50,
) -> list[dict]:
    """
    Ranks products by gross profit generated in the given period.
    """
    if not start_date:
        start_date = (date.today() - timedelta(days=30))
    if not end_date:
        end_date = date.today()

    rows = session.execute(
        select(
            Product.id,
            Product.sku,
            Product.name,
            Product.base_uom,
            Product.cost_price_santim,
            Product.selling_price_santim,
            func.coalesce(func.sum(InvoiceItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(InvoiceItem.subtotal_santim), 0).label("revenue_santim"),
            func.coalesce(func.sum(InvoiceItem.quantity * InvoiceItem.unit_cost_santim), 0).label("cogs_santim"),
            func.coalesce(func.sum(InvoiceItem.gross_profit_santim), 0).label("gross_profit_santim"),
        )
        .join(InvoiceItem, InvoiceItem.product_id == Product.id)
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(
            Product.tenant_id == tenant_id,
            Invoice.issued_date >= start_date,
            Invoice.issued_date <= end_date,
            Invoice.state != "void",
        )
        .group_by(Product.id)
        .order_by(func.sum(InvoiceItem.gross_profit_santim).desc())
        .limit(limit)
    ).all()

    results = []
    for r in rows:
        rev = int(r.revenue_santim)
        gp = int(r.gross_profit_santim)
        margin = calculate_gross_margin_percentage(rev, gp)
        results.append({
            "product_id": str(r.id),
            "sku": r.sku,
            "name": r.name,
            "base_uom": r.base_uom,
            "current_cost_santim": r.cost_price_santim,
            "current_selling_price_santim": r.selling_price_santim,
            "units_sold": int(r.units_sold),
            "revenue_santim": rev,
            "cogs_santim": int(r.cogs_santim),
            "gross_profit_santim": gp,
            "gross_margin_percentage": margin,
        })
    return results


def get_category_profitability(
    session: Session,
    tenant_id: uuid.UUID,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict]:
    """
    Aggregates revenue, cost, and gross profit by product category.
    """
    if not start_date:
        start_date = (date.today() - timedelta(days=30))
    if not end_date:
        end_date = date.today()

    rows = session.execute(
        select(
            ProductCategory.id,
            ProductCategory.name,
            func.coalesce(func.sum(InvoiceItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(InvoiceItem.subtotal_santim), 0).label("revenue_santim"),
            func.coalesce(func.sum(InvoiceItem.quantity * InvoiceItem.unit_cost_santim), 0).label("cogs_santim"),
            func.coalesce(func.sum(InvoiceItem.gross_profit_santim), 0).label("gross_profit_santim"),
        )
        .join(Product, Product.category_id == ProductCategory.id)
        .join(InvoiceItem, InvoiceItem.product_id == Product.id)
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(
            ProductCategory.tenant_id == tenant_id,
            Invoice.issued_date >= start_date,
            Invoice.issued_date <= end_date,
            Invoice.state != "void",
        )
        .group_by(ProductCategory.id, ProductCategory.name)
        .order_by(func.sum(InvoiceItem.gross_profit_santim).desc())
    ).all()

    results = []
    for r in rows:
        rev = int(r.revenue_santim)
        gp = int(r.gross_profit_santim)
        margin = calculate_gross_margin_percentage(rev, gp)
        results.append({
            "category_id": str(r.id),
            "name": r.name,
            "units_sold": int(r.units_sold),
            "revenue_santim": rev,
            "cogs_santim": int(r.cogs_santim),
            "gross_profit_santim": gp,
            "gross_margin_percentage": margin,
        })
    return results


def get_sales_velocity(
    session: Session,
    tenant_id: uuid.UUID,
    days: int = 30,
) -> list[dict]:
    """
    Calculates sales velocity (units/day) and Days of Inventory Remaining (DIR).
    Identifies high-velocity items and understocked / overstocked products.
    """
    days = max(1, days)
    start_date = date.today() - timedelta(days=days)

    products = session.execute(
        select(
            Product.id,
            Product.sku,
            Product.name,
            Product.min_stock_level,
            Product.cost_price_santim,
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("on_hand"),
        )
        .outerjoin(StockLevel, StockLevel.product_id == Product.id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id)
    ).all()

    # Sales units in period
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

    results = []
    for p in products:
        on_hand = int(p.on_hand)
        units_sold = sales_map.get(p.id, 0)
        daily_velocity = round(units_sold / days, 2)

        if daily_velocity > 0:
            dir_days = round(on_hand / daily_velocity, 1)
        else:
            dir_days = None

        if on_hand == 0:
            status = "OUT_OF_STOCK"
        elif dir_days is not None and dir_days <= 7:
            status = "CRITICAL_LOW"
        elif dir_days is not None and dir_days <= 14:
            status = "LOW_STOCK"
        elif dir_days is not None and dir_days > 90:
            status = "OVERSTOCKED"
        elif daily_velocity == 0 and on_hand > 0:
            status = "DEAD_STOCK"
        else:
            status = "HEALTHY"

        results.append({
            "product_id": str(p.id),
            "sku": p.sku,
            "name": p.name,
            "on_hand": on_hand,
            "units_sold_in_period": units_sold,
            "daily_velocity": daily_velocity,
            "days_of_inventory_remaining": dir_days,
            "status": status,
        })

    # Sort: Most critical items first
    priority_order = {"OUT_OF_STOCK": 0, "CRITICAL_LOW": 1, "LOW_STOCK": 2, "DEAD_STOCK": 3, "OVERSTOCKED": 4, "HEALTHY": 5}
    results.sort(key=lambda x: (priority_order.get(x["status"], 99), -(x["daily_velocity"] or 0)))
    return results


def detect_dead_stock(
    session: Session,
    tenant_id: uuid.UUID,
    days_inactive: int = 30,
) -> list[dict]:
    """
    Finds active products with stock on hand that have had ZERO sales movements
    in the last N days. Quantifies trapped working capital.
    """
    cutoff_date = date.today() - timedelta(days=days_inactive)

    products_with_stock = session.execute(
        select(
            Product.id,
            Product.sku,
            Product.name,
            Product.cost_price_santim,
            func.sum(StockLevel.quantity_on_hand).label("on_hand"),
        )
        .join(StockLevel, StockLevel.product_id == Product.id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id)
        .having(func.sum(StockLevel.quantity_on_hand) > 0)
    ).all()

    # Active items sold recently
    recent_sold_ids = set(
        session.execute(
            select(InvoiceItem.product_id)
            .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
            .where(
                InvoiceItem.tenant_id == tenant_id,
                Invoice.issued_date >= cutoff_date,
                Invoice.state != "void",
            )
            .distinct()
        ).scalars().all()
    )

    dead_stock = []
    for p in products_with_stock:
        if p.id not in recent_sold_ids:
            on_hand = int(p.on_hand)
            trapped_capital = on_hand * p.cost_price_santim
            dead_stock.append({
                "product_id": str(p.id),
                "sku": p.sku,
                "name": p.name,
                "on_hand": on_hand,
                "unit_cost_santim": p.cost_price_santim,
                "trapped_capital_santim": trapped_capital,
                "days_inactive": days_inactive,
            })

    dead_stock.sort(key=lambda x: x["trapped_capital_santim"], reverse=True)
    return dead_stock


def get_margin_alerts(
    session: Session,
    tenant_id: uuid.UUID,
) -> list[dict]:
    """
    Detects pricing risks:
    - Products selling below current cost (negative gross margin).
    - Products with razor thin margin (< 5%).
    """
    products = session.execute(
        select(Product)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
    ).scalars().all()

    alerts = []
    for p in products:
        if p.selling_price_santim < p.cost_price_santim and p.cost_price_santim > 0:
            loss_per_unit = p.cost_price_santim - p.selling_price_santim
            margin = calculate_gross_margin_percentage(p.selling_price_santim, p.selling_price_santim - p.cost_price_santim)
            alerts.append({
                "type": "SELLING_BELOW_COST",
                "severity": "CRITICAL",
                "product_id": str(p.id),
                "sku": p.sku,
                "name": p.name,
                "selling_price_santim": p.selling_price_santim,
                "cost_price_santim": p.cost_price_santim,
                "unit_loss_santim": loss_per_unit,
                "gross_margin_percentage": margin,
                "message": f"'{p.name}' is selling for {p.selling_price_santim/100:.2f} ETB but costs {p.cost_price_santim/100:.2f} ETB ({loss_per_unit/100:.2f} ETB loss/unit).",
            })
        elif p.selling_price_santim > 0 and p.cost_price_santim > 0:
            gp = p.selling_price_santim - p.cost_price_santim
            margin = calculate_gross_margin_percentage(p.selling_price_santim, gp)
            if margin < 5.0:
                alerts.append({
                    "type": "LOW_MARGIN",
                    "severity": "WARNING",
                    "product_id": str(p.id),
                    "sku": p.sku,
                    "name": p.name,
                    "selling_price_santim": p.selling_price_santim,
                    "cost_price_santim": p.cost_price_santim,
                    "unit_profit_santim": gp,
                    "gross_margin_percentage": margin,
                    "message": f"'{p.name}' has a thin margin of {margin}%.",
                })
    return alerts


def compute_inventory_margin_health(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    days: int = 30,
    expiry_days: int = 30,
    margin_threshold_pct: float = 10.0,
) -> dict:
    """
    Strictly read-only BI engine for Inventory Margin Health:
    - Real period gross profit (revenue_santim - cogs_santim) & gross margin %.
    - Margin Compression Alerts (products with retail margin < threshold, e.g. <10%,
      cross-referenced with recent supplier cost inflation).
    - Near-Expiry / Expired Batch Alerts & Overstocked SKU Alerts with concrete
      merchant actions (repricing, bundle promotions, reorder pauses).
    """
    set_tenant(session, tenant_id)
    now = datetime.now(timezone.utc)
    today = now.date()
    start_date = today - timedelta(days=max(1, days))

    # 1. Core Financial KPIs
    kpis = get_inventory_dashboard_kpis(session, tenant_id, start_date=start_date, end_date=today)

    # 2. Recent stock_received events to inspect landed cost inflation
    cutoff_dt = now - timedelta(days=max(1, days))
    receive_events = session.execute(
        select(Event)
        .where(
            Event.tenant_id == tenant_id,
            Event.event_type == "inventory.stock_received",
            Event.created_at >= cutoff_dt,
        )
        .order_by(Event.created_at.desc())
    ).scalars().all()

    latest_cost_shift_by_prod: dict[str, dict] = {}
    recent_cost_changes: list[dict] = []
    for ev in receive_events:
        payload = ev.payload or {}
        for item in payload.get("items", []):
            pid = item.get("product_id")
            prev_cost = int(item.get("previous_cost_santim", 0) or 0)
            new_cost = int(item.get("new_cost_santim", 0) or 0)
            if pid and pid not in latest_cost_shift_by_prod:
                latest_cost_shift_by_prod[pid] = {
                    "previous_cost_santim": prev_cost,
                    "new_cost_santim": new_cost,
                    "received_at": ev.created_at.isoformat(),
                }
            if prev_cost > 0 and new_cost != prev_cost:
                recent_cost_changes.append({
                    "product_id": pid,
                    "sku": item.get("sku", ""),
                    "name": item.get("name", ""),
                    "previous_cost_santim": prev_cost,
                    "new_cost_santim": new_cost,
                    "delta_santim": new_cost - prev_cost,
                    "received_at": ev.created_at.isoformat(),
                })

    # 3. Margin Compression Alerts (< margin_threshold_pct)
    products = session.execute(
        select(
            Product,
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("on_hand"),
        )
        .outerjoin(StockLevel, StockLevel.product_id == Product.id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id)
    ).all()

    velocity_list = get_sales_velocity(session, tenant_id, days=days)
    velocity_by_pid = {v["product_id"]: v for v in velocity_list}

    margin_compression_alerts: list[dict] = []
    overstock_alerts: list[dict] = []

    for prod, on_hand_raw in products:
        on_hand = int(on_hand_raw)
        pid_str = str(prod.id)
        if prod.selling_price_santim > 0 and prod.cost_price_santim > 0:
            gp_unit = prod.selling_price_santim - prod.cost_price_santim
            margin_pct = calculate_gross_margin_percentage(prod.selling_price_santim, gp_unit)
            if margin_pct < margin_threshold_pct:
                sev = "CRITICAL" if margin_pct < 0 else ("HIGH" if margin_pct < 5.0 else "WARNING")
                rec_price_santim = int(math.ceil(prod.cost_price_santim / 0.85))
                shift = latest_cost_shift_by_prod.get(pid_str)
                cost_context = ""
                if shift and shift["new_cost_santim"] > shift["previous_cost_santim"] > 0:
                    cost_context = (
                        f" Restock cost rose from {shift['previous_cost_santim']/100:.2f} to "
                        f"{shift['new_cost_santim']/100:.2f} ETB."
                    )
                margin_compression_alerts.append({
                    "product_id": pid_str,
                    "sku": prod.sku,
                    "name": prod.name,
                    "selling_price_santim": prod.selling_price_santim,
                    "cost_price_santim": prod.cost_price_santim,
                    "previous_cost_santim": shift["previous_cost_santim"] if shift else prod.cost_price_santim,
                    "new_cost_santim": prod.cost_price_santim,
                    "margin_pct": margin_pct,
                    "severity": sev,
                    "recommended_selling_price_santim": rec_price_santim,
                    "recommended_action": (
                        f"Retail margin is {margin_pct}% (below {margin_threshold_pct:.0f}% target).{cost_context} "
                        f"Adjust retail price from {prod.selling_price_santim/100:.2f} ETB to "
                        f"{rec_price_santim/100:.2f} ETB to restore a 15% margin."
                    ),
                })

        # Overstock check: exceeds max_stock_level or > 90 days inventory remaining
        vel_info = velocity_by_pid.get(pid_str)
        dir_days = vel_info["days_of_inventory_remaining"] if vel_info else None
        is_over_max = prod.max_stock_level > 0 and on_hand > prod.max_stock_level
        is_high_dir = dir_days is not None and dir_days > 90 and on_hand > 0
        if is_over_max or is_high_dir:
            trapped = on_hand * prod.cost_price_santim
            reason_detail = (
                f"exceeds max stock target ({on_hand} vs {prod.max_stock_level} {prod.base_uom})"
                if is_over_max
                else f"at {dir_days} days of supply (> 90 days)"
            )
            overstock_alerts.append({
                "alert_type": "OVERSTOCKED",
                "product_id": pid_str,
                "sku": prod.sku,
                "name": prod.name,
                "batch_number": None,
                "expiry_date": None,
                "days_remaining": int(dir_days) if dir_days is not None else None,
                "quantity": on_hand,
                "at_risk_value_santim": trapped,
                "urgency": "MEDIUM",
                "recommended_action": (
                    f"Overstocked: {on_hand} {prod.base_uom} {reason_detail} "
                    f"({trapped/100:.2f} ETB tied up). Pause supplier reorders and run a multi-pack bundle promotion."
                ),
            })

    margin_compression_alerts.sort(key=lambda a: a["margin_pct"])

    # 4. Near-Expiry & Expired Batch Alerts
    exp_cutoff = today + timedelta(days=max(1, expiry_days))
    batches = session.execute(
        select(ProductBatch, Product)
        .join(Product, Product.id == ProductBatch.product_id)
        .where(
            ProductBatch.tenant_id == tenant_id,
            ProductBatch.remaining_quantity > 0,
            ProductBatch.is_quarantined.is_(False),
            ProductBatch.expiry_date.isnot(None),
            ProductBatch.expiry_date <= exp_cutoff,
        )
        .order_by(ProductBatch.expiry_date.asc())
    ).all()

    near_expiry_alerts: list[dict] = []
    for batch, prod in batches:
        days_left = (batch.expiry_date - today).days
        at_risk = batch.remaining_quantity * batch.unit_cost_santim
        if days_left < 0:
            alert_type = "EXPIRED"
            urgency = "HIGH"
            action = (
                f"Batch {batch.batch_number} ({batch.remaining_quantity} {prod.base_uom}) expired on "
                f"{batch.expiry_date.isoformat()}. Quarantine immediately and write off {at_risk/100:.2f} ETB."
            )
        else:
            alert_type = "NEAR_EXPIRY"
            urgency = "HIGH" if days_left <= 14 else "MEDIUM"
            action = (
                f"Batch {batch.batch_number} expires in {days_left} day(s) on {batch.expiry_date.isoformat()} "
                f"({batch.remaining_quantity} {prod.base_uom}, {at_risk/100:.2f} ETB at risk). "
                f"Prioritize FEFO shelf placement and run a clearance bundle promotion."
            )
        near_expiry_alerts.append({
            "alert_type": alert_type,
            "product_id": str(prod.id),
            "sku": prod.sku,
            "name": prod.name,
            "batch_number": batch.batch_number,
            "expiry_date": batch.expiry_date.isoformat(),
            "days_remaining": days_left,
            "quantity": batch.remaining_quantity,
            "at_risk_value_santim": at_risk,
            "urgency": urgency,
            "recommended_action": action,
        })

    return {
        "period_days": days,
        "period_revenue_santim": kpis["period_revenue_santim"],
        "period_cogs_santim": kpis["period_cogs_santim"],
        "period_gross_profit_santim": kpis["period_gross_profit_santim"],
        "period_gross_margin_percentage": kpis["period_gross_margin_percentage"],
        "total_stock_value_cost_santim": kpis["total_stock_value_cost_santim"],
        "total_stock_value_retail_santim": kpis["total_stock_value_retail_santim"],
        "margin_compression_alerts": margin_compression_alerts,
        "near_expiry_alerts": near_expiry_alerts,
        "overstock_alerts": overstock_alerts,
        "recent_cost_changes": recent_cost_changes[:20],
    }


def get_sku_analytics_overview(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    days: int = 30,
) -> list[dict]:
    """
    Unified read-only per-SKU analytics combining catalog pricing/costing,
    realized period revenue/COGS/gross profit (integer santim), sales velocity,
    and dead-stock flags across all active SKUs (including zero-sale SKUs).
    """
    set_tenant(session, tenant_id)
    window_days = max(1, days)
    start_date = date.today() - timedelta(days=window_days)

    product_rows = session.execute(
        select(
            Product,
            ProductCategory.name.label("category_name"),
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("on_hand"),
        )
        .outerjoin(ProductCategory, ProductCategory.id == Product.category_id)
        .outerjoin(StockLevel, StockLevel.product_id == Product.id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id, ProductCategory.name)
        .order_by(Product.name.asc())
    ).all()

    sales_rows = session.execute(
        select(
            InvoiceItem.product_id,
            func.coalesce(func.sum(InvoiceItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(InvoiceItem.subtotal_santim), 0).label("revenue_santim"),
            func.coalesce(func.sum(InvoiceItem.quantity * InvoiceItem.unit_cost_santim), 0).label("cogs_santim"),
            func.coalesce(func.sum(InvoiceItem.gross_profit_santim), 0).label("gross_profit_santim"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(
            InvoiceItem.tenant_id == tenant_id,
            Invoice.issued_date >= start_date,
            Invoice.state != "void",
        )
        .group_by(InvoiceItem.product_id)
    ).all()

    sales_map = {
        row.product_id: {
            "units_sold": int(row.units_sold),
            "revenue_santim": int(row.revenue_santim),
            "cogs_santim": int(row.cogs_santim),
            "gross_profit_santim": int(row.gross_profit_santim),
        }
        for row in sales_rows
    }

    results: list[dict] = []
    for prod, category_name, on_hand_raw in product_rows:
        on_hand = int(on_hand_raw)
        sold = sales_map.get(prod.id, {})
        units_sold = sold.get("units_sold", 0)
        revenue_santim = sold.get("revenue_santim", 0)
        cogs_santim = sold.get("cogs_santim", 0)
        gross_profit_santim = sold.get("gross_profit_santim", 0)

        unit_profit_santim = prod.selling_price_santim - prod.cost_price_santim
        catalog_margin_pct = calculate_gross_margin_percentage(prod.selling_price_santim, unit_profit_santim)
        realized_margin_pct = (
            calculate_gross_margin_percentage(revenue_santim, gross_profit_santim)
            if revenue_santim > 0
            else catalog_margin_pct
        )

        daily_velocity = round(units_sold / window_days, 2)
        dir_days = round(on_hand / daily_velocity, 1) if daily_velocity > 0 else None
        is_dead_stock = on_hand > 0 and units_sold == 0
        trapped_capital_santim = on_hand * prod.cost_price_santim if is_dead_stock else 0

        if on_hand == 0:
            velocity_status = "OUT_OF_STOCK"
        elif dir_days is not None and dir_days <= 7:
            velocity_status = "CRITICAL_LOW"
        elif dir_days is not None and dir_days <= 14:
            velocity_status = "LOW_STOCK"
        elif dir_days is not None and dir_days > 90:
            velocity_status = "OVERSTOCKED"
        elif is_dead_stock:
            velocity_status = "DEAD_STOCK"
        else:
            velocity_status = "HEALTHY"

        margin_alert: str | None = None
        if prod.cost_price_santim > 0 and prod.selling_price_santim < prod.cost_price_santim:
            margin_alert = "SELLING_BELOW_COST"
        elif prod.cost_price_santim > 0 and prod.selling_price_santim > 0 and catalog_margin_pct < 5.0:
            margin_alert = "LOW_MARGIN"

        results.append({
            "product_id": str(prod.id),
            "sku": prod.sku,
            "barcode": prod.barcode,
            "name": prod.name,
            "base_uom": prod.base_uom,
            "category_name": category_name,
            "cost_price_santim": prod.cost_price_santim,
            "selling_price_santim": prod.selling_price_santim,
            "unit_profit_santim": unit_profit_santim,
            "catalog_margin_percentage": catalog_margin_pct,
            "on_hand": on_hand,
            "stock_value_cost_santim": on_hand * prod.cost_price_santim,
            "stock_value_retail_santim": on_hand * prod.selling_price_santim,
            "units_sold": units_sold,
            "revenue_santim": revenue_santim,
            "cogs_santim": cogs_santim,
            "gross_profit_santim": gross_profit_santim,
            "gross_margin_percentage": realized_margin_pct,
            "daily_velocity": daily_velocity,
            "days_of_inventory_remaining": dir_days,
            "is_dead_stock": is_dead_stock,
            "trapped_capital_santim": trapped_capital_santim,
            "velocity_status": velocity_status,
            "margin_alert": margin_alert,
        })

    results.sort(key=lambda r: (-r["gross_profit_santim"], -r["units_sold"], r["name"]))
    return results
