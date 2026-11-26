"""
app/reports/daily_close_briefing.py

Daily Business Briefing & Action Plan service for End-of-Day Daily Close (የዕለት የንግድ ማጠቃለያ).
Generates an actionable 3-part structured briefing:
  Part 1: What Happened Today (financial totals, cash drawer, credit delta, vs 7-day average)
  Part 2: Why It Happened (top revenue SKUs, variance root-causes, credit dynamics)
  Part 3: What To Do Tomorrow (prioritized operational actions: restock, collections, verification)

Strictly read-only; never mutates financial ledger or state.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.inventory.analytics import compute_inventory_margin_health
from app.inventory.costing import calculate_gross_margin_percentage
from app.kernel.daily_close import get_daily_close_preview
from app.kernel.enums import InvoiceState, MatchState
from app.kernel.ethiopian_calendar import gregorian_to_ethiopian
from app.kernel.models import Event, Invoice, InvoiceItem, PaymentLine, PaymentMatch, Product, Retailer, StockLevel
from app.kernel.money import santim_to_etb
from app.kernel.tenant import set_tenant


@dataclass
class TopSKUBriefingItem:
    sku: str
    name: str
    units_sold: int
    revenue_etb: float


@dataclass
class ActionItem:
    priority: int
    category: str  # 'INVENTORY' | 'CREDIT_COLLECTION' | 'LIQUIDITY_AUDIT'
    title: str
    description: str
    urgency: str  # 'HIGH' | 'MEDIUM' | 'INFO'


@dataclass
class Part1WhatHappened:
    shift_date: date
    gross_sales_etb: float
    net_cash_collected_etb: float
    digital_transfers_total_etb: float
    credit_delta_etb: float
    cash_variance_etb: float
    variance_status: str  # 'BALANCED' | 'SHORT' | 'OVER' | 'PENDING_COUNT'
    sales_growth_vs_7day_avg_pct: float
    total_cogs_etb: float = 0.0
    gross_profit_etb: float = 0.0
    gross_margin_pct: float = 0.0
    total_cogs_santim: int = 0
    gross_profit_santim: int = 0
    cash_expenses_etb: float = 0.0
    net_cash_flow_etb: float = 0.0
    voided_sales_count: int = 0


@dataclass
class Part2WhyItHappened:
    top_revenue_skus: list[TopSKUBriefingItem]
    cash_variance_narrative: str
    credit_expansion_narrative: str
    tender_mix_narrative: str
    gross_margin_narrative: str = ""
    expense_insight_narrative: str = ""


@dataclass
class Part3WhatToDoTomorrow:
    prioritized_actions: list[ActionItem]
    margin_compression_alerts: list[dict] | None = None
    batch_health_alerts: list[dict] | None = None


@dataclass
class DailyCloseBriefingReport:
    tenant_id: uuid.UUID
    shift_date: date
    what_happened: Part1WhatHappened
    why_it_happened: Part2WhyItHappened
    what_to_do_tomorrow: Part3WhatToDoTomorrow
    ethiopian_date_am: str = ""
    ethiopian_date_bilingual: str = ""


def compute_daily_close_briefing(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    shift_date: date | None = None,
) -> DailyCloseBriefingReport:
    """
    Computes the 3-part Daily Close Intelligence Briefing for a specific shift date.
    Strictly read-only.
    """
    set_tenant(session, tenant_id)
    target_date = shift_date or datetime.now(timezone.utc).date()

    # 1. Fetch current preview numbers
    preview = get_daily_close_preview(session, tenant_id=tenant_id, shift_date=target_date)

    # 2. Compute 7-day average sales prior to shift_date
    prior_7_start = target_date - timedelta(days=7)
    prior_1_end = target_date - timedelta(days=1)

    prior_invoices = session.execute(
        select(Invoice.amount_santim).where(
            Invoice.tenant_id == tenant_id,
            Invoice.issued_date >= prior_7_start,
            Invoice.issued_date <= prior_1_end,
            Invoice.state != InvoiceState.VOID.value,
        )
    ).scalars().all()

    prior_total_santim = sum(prior_invoices)
    avg_prior_daily_sales_santim = (prior_total_santim / 7.0) if prior_total_santim > 0 else 0.0

    if avg_prior_daily_sales_santim > 0:
        sales_growth_pct = round(
            ((preview.gross_sales_santim - avg_prior_daily_sales_santim) / avg_prior_daily_sales_santim) * 100.0,
            1,
        )
    else:
        sales_growth_pct = 0.0

    # 3. Determine Variance Status
    if preview.is_already_closed:
        var_santim = preview.existing_variance_santim or 0
        if var_santim == 0:
            variance_status = "BALANCED"
        elif var_santim < 0:
            variance_status = "SHORT"
        else:
            variance_status = "OVER"
        cash_variance_etb = santim_to_etb(var_santim)
    else:
        variance_status = "PENDING_COUNT"
        cash_variance_etb = 0.0

    digital_total_santim = preview.expected_telebirr_santim + preview.expected_cbe_santim

    # 3b. Real Daily COGS & Gross Profit (from itemized invoices on target_date)
    target_invoices = session.execute(
        select(Invoice.id).where(
            Invoice.tenant_id == tenant_id,
            Invoice.issued_date == target_date,
            Invoice.state != InvoiceState.VOID.value,
        )
    ).scalars().all()

    total_cogs_santim = 0
    itemized_revenue_santim = 0
    if target_invoices:
        itemized_inv_ids = session.execute(
            select(InvoiceItem.invoice_id)
            .where(
                InvoiceItem.tenant_id == tenant_id,
                InvoiceItem.invoice_id.in_(target_invoices),
            )
            .distinct()
        ).scalars().all()
        if itemized_inv_ids:
            itemized_revenue_santim = int(
                session.execute(
                    select(func.coalesce(func.sum(Invoice.amount_santim), 0)).where(
                        Invoice.tenant_id == tenant_id,
                        Invoice.id.in_(itemized_inv_ids),
                    )
                ).scalar_one()
            )
            total_cogs_santim = int(
                session.execute(
                    select(
                        func.coalesce(func.sum(InvoiceItem.quantity * InvoiceItem.unit_cost_santim), 0)
                    ).where(
                        InvoiceItem.tenant_id == tenant_id,
                        InvoiceItem.invoice_id.in_(itemized_inv_ids),
                    )
                ).scalar_one()
            )

    gross_profit_santim = (
        itemized_revenue_santim - total_cogs_santim if itemized_revenue_santim > 0 else 0
    )
    gross_margin_pct = calculate_gross_margin_percentage(itemized_revenue_santim, gross_profit_santim)

    # Read-only Margin & Batch Health Intelligence (compression < 10%, near-expiry, overstock)
    margin_health = compute_inventory_margin_health(session, tenant_id)
    margin_alerts = margin_health["margin_compression_alerts"]
    batch_alerts = margin_health["near_expiry_alerts"] + margin_health["overstock_alerts"]

    # 3c. Count voided POS sales on target_date (read-only)
    void_evs = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "pos.sale_voided",
        )
    ).scalars().all()
    today_voids = [ev for ev in void_evs if ev.payload.get("void_date") == target_date.isoformat()]
    voided_sales_count = len(today_voids)

    cash_expenses_etb = santim_to_etb(preview.total_expenses_santim)
    net_cash_flow_etb = santim_to_etb(preview.expected_cash_santim)

    what_happened = Part1WhatHappened(
        shift_date=target_date,
        gross_sales_etb=santim_to_etb(preview.gross_sales_santim),
        net_cash_collected_etb=santim_to_etb(preview.cash_inflows_santim),
        digital_transfers_total_etb=santim_to_etb(digital_total_santim),
        credit_delta_etb=santim_to_etb(preview.net_receivables_delta_santim),
        cash_variance_etb=cash_variance_etb,
        variance_status=variance_status,
        sales_growth_vs_7day_avg_pct=sales_growth_pct,
        total_cogs_etb=santim_to_etb(total_cogs_santim),
        gross_profit_etb=santim_to_etb(gross_profit_santim),
        gross_margin_pct=gross_margin_pct,
        total_cogs_santim=total_cogs_santim,
        gross_profit_santim=gross_profit_santim,
        cash_expenses_etb=cash_expenses_etb,
        net_cash_flow_etb=net_cash_flow_etb,
        voided_sales_count=voided_sales_count,
    )

    # 4. Part 2: Why It Happened
    # 4a. Top Selling SKUs on target_date
    top_skus: list[TopSKUBriefingItem] = []
    if target_invoices:
        sku_rows = session.execute(
            select(
                InvoiceItem.product_id,
                func.sum(InvoiceItem.quantity).label("units"),
                func.sum(InvoiceItem.subtotal_santim).label("rev_santim"),
            )
            .where(
                InvoiceItem.tenant_id == tenant_id,
                InvoiceItem.invoice_id.in_(target_invoices),
            )
            .group_by(InvoiceItem.product_id)
            .order_by(desc("rev_santim"))
            .limit(5)
        ).all()

        for pid, units, rev in sku_rows:
            prod = session.execute(
                select(Product).where(Product.tenant_id == tenant_id, Product.id == pid)
            ).scalar_one_or_none()
            if prod:
                top_skus.append(
                    TopSKUBriefingItem(
                        sku=prod.sku,
                        name=prod.name,
                        units_sold=int(units),
                        revenue_etb=santim_to_etb(int(rev)),
                    )
                )

    # 4b. Cash Variance Narrative
    if variance_status == "BALANCED":
        cash_narrative = "Physical cash counted perfectly matches recorded POS transactions and credit collections."
    elif variance_status == "SHORT":
        cash_narrative = (
            f"Cash drawer is short by {abs(cash_variance_etb):.2f} ETB. "
            "Verify unrecorded petty cash expenses, uncollected change, or manual cash disbursements."
        )
    elif variance_status == "OVER":
        cash_narrative = (
            f"Cash drawer has an overage of {cash_variance_etb:.2f} ETB. "
            "Check for cash sales completed without registering an invoice or overpayment by customer."
        )
    else:
        cash_narrative = "Cash drawer count is pending end-of-day physical count and cashier sign-off."

    # 4c. Credit Expansion Narrative
    if preview.net_receivables_delta_santim > 0:
        credit_narrative = (
            f"Net receivables expanded by {santim_to_etb(preview.net_receivables_delta_santim):.2f} ETB "
            f"(Issued: {santim_to_etb(preview.credit_issued_santim):.2f} ETB, Repaid: {santim_to_etb(preview.credit_repaid_santim):.2f} ETB). "
            "More customer debt was extended than collected today."
        )
    elif preview.net_receivables_delta_santim < 0:
        credit_narrative = (
            f"Net receivables contracted by {abs(santim_to_etb(preview.net_receivables_delta_santim)):.2f} ETB "
            f"(Repaid: {santim_to_etb(preview.credit_repaid_santim):.2f} ETB vs Issued: {santim_to_etb(preview.credit_issued_santim):.2f} ETB). "
            "Strong customer debt recovery improved liquidity today."
        )
    else:
        credit_narrative = "Customer credit balance remained stable today with equal or zero extensions and collections."

    # 4d. Tender Mix Narrative
    total_inflow_santim = preview.expected_cash_santim + digital_total_santim
    if total_inflow_santim > 0:
        tb_pct = round((preview.expected_telebirr_santim / total_inflow_santim) * 100.0, 1)
        cbe_pct = round((preview.expected_cbe_santim / total_inflow_santim) * 100.0, 1)
        cash_pct = round((preview.expected_cash_santim / total_inflow_santim) * 100.0, 1)
        tender_narrative = (
            f"Settlement mix: Cash {cash_pct}%, Telebirr {tb_pct}%, CBE Birr {cbe_pct}%. "
            f"Digital transfers verified: {preview.digital_l2_verified_count} L2 reference(s), "
            f"{preview.digital_unverified_count} unverified."
        )
    else:
        tender_narrative = "No recorded settlements or payment lines recorded for this date."

    if itemized_revenue_santim > 0:
        margin_narrative = (
            f"Realized Gross Profit: {santim_to_etb(gross_profit_santim):.2f} ETB "
            f"({gross_margin_pct}% margin on {santim_to_etb(itemized_revenue_santim):.2f} ETB revenue "
            f"and {santim_to_etb(total_cogs_santim):.2f} ETB COGS)."
        )
        if margin_alerts:
            margin_narrative += (
                f" Margin compression alert on {len(margin_alerts)} active SKU(s) (<10% margin)."
            )
    else:
        margin_narrative = "No itemized POS sales with COGS recorded for this shift date."
        if margin_alerts:
            margin_narrative += (
                f" Notice: {len(margin_alerts)} SKU(s) currently have compressed retail margins (<10%)."
            )

    # 4e. Expense & Void Oversight Narrative
    expense_notes: list[str] = []
    breakdown = preview.expense_breakdown_santim or {}
    high_expense_flag = (
        preview.total_expenses_santim > 0
        and preview.cash_inflows_santim > 0
        and (preview.total_expenses_santim * 100) > (preview.cash_inflows_santim * 15)
    )
    if preview.total_expenses_santim > 0:
        top_cat = max(breakdown.items(), key=lambda kv: kv[1])[0] if breakdown else "other"
        top_amt_etb = santim_to_etb(breakdown.get(top_cat, preview.total_expenses_santim))
        if high_expense_flag:
            expense_notes.append(
                f"Cash expenses ({cash_expenses_etb:.2f} ETB) exceeded 15% of daily cash inflows, "
                f"led by '{top_cat}' ({top_amt_etb:.2f} ETB)."
            )
        else:
            expense_notes.append(
                f"Total petty cash expenses: {cash_expenses_etb:.2f} ETB (top category: {top_cat} {top_amt_etb:.2f} ETB)."
            )
    if voided_sales_count > 0:
        expense_notes.append(
            f"{voided_sales_count} POS sale(s) were voided today — review void reasons for owner oversight."
        )
    expense_insight_narrative = " ".join(expense_notes)

    why_it_happened = Part2WhyItHappened(
        top_revenue_skus=top_skus,
        cash_variance_narrative=cash_narrative,
        credit_expansion_narrative=credit_narrative,
        tender_mix_narrative=tender_narrative,
        gross_margin_narrative=margin_narrative,
        expense_insight_narrative=expense_insight_narrative,
    )

    # 5. Part 3: What To Do Tomorrow (Prioritized Actions)
    actions: list[ActionItem] = []

    # Priority 1: Stock Replenishment / Margin Compression / Batch Health
    low_stock_rows = session.execute(
        select(
            Product,
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("on_hand"),
        )
        .outerjoin(StockLevel, Product.id == StockLevel.product_id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id)
    ).all()

    depleted_prods = []
    for p, on_hand in low_stock_rows:
        on_hand_qty = int(on_hand)
        if on_hand_qty <= p.min_stock_level:
            depleted_prods.append((p, on_hand_qty))

    if depleted_prods:
        # Sort by most depleted relative to min stock
        depleted_prods.sort(key=lambda item: item[1] - item[0].min_stock_level)
        most_critical = depleted_prods[0][0]
        curr_qty = depleted_prods[0][1]
        urgency = "HIGH" if curr_qty == 0 else "MEDIUM"
        actions.append(
            ActionItem(
                priority=1,
                category="INVENTORY",
                title=f"Reorder Fast-Moving SKU: {most_critical.name}",
                description=(
                    f"Stock is at {curr_qty} {most_critical.base_uom} (minimum threshold: {most_critical.min_stock_level}). "
                    f"Place replenishment order with supplier to avoid lost revenue."
                ),
                urgency=urgency,
            )
        )
    elif margin_alerts:
        top_m = margin_alerts[0]
        actions.append(
            ActionItem(
                priority=1,
                category="INVENTORY",
                title=f"Margin Compression Alert: {top_m['name']} ({top_m['margin_pct']}%)",
                description=top_m["recommended_action"],
                urgency="HIGH" if top_m["severity"] in ("CRITICAL", "HIGH") else "MEDIUM",
            )
        )
    elif batch_alerts:
        top_b = batch_alerts[0]
        actions.append(
            ActionItem(
                priority=1,
                category="INVENTORY",
                title=f"Batch Alert ({top_b['alert_type']}): {top_b['name']}",
                description=top_b["recommended_action"],
                urgency=top_b["urgency"],
            )
        )
    else:
        actions.append(
            ActionItem(
                priority=1,
                category="INVENTORY",
                title="Inventory Status Healthy",
                description="All active product stock levels, unit margins, and batch dates are healthy.",
                urgency="INFO",
            )
        )

    # Priority 2: Overdue & Open Credit Recovery Follow-ups
    matched_sq = (
        select(
            PaymentMatch.invoice_id.label("invoice_id"),
            func.coalesce(func.sum(PaymentMatch.matched_santim), 0).label("paid_santim"),
        )
        .where(
            PaymentMatch.tenant_id == tenant_id,
            PaymentMatch.state == MatchState.CONFIRMED.value,
        )
        .group_by(PaymentMatch.invoice_id)
        .subquery()
    )
    open_receivable_rows = session.execute(
        select(
            Invoice,
            Retailer,
            (Invoice.amount_santim - func.coalesce(matched_sq.c.paid_santim, 0)).label("remaining_santim"),
        )
        .outerjoin(Retailer, Invoice.retailer_id == Retailer.id)
        .outerjoin(matched_sq, Invoice.id == matched_sq.c.invoice_id)
        .where(
            Invoice.tenant_id == tenant_id,
            Invoice.state.in_([InvoiceState.OPEN.value, InvoiceState.PARTIALLY_PAID.value]),
        )
        .order_by(Invoice.due_date.asc(), Invoice.issued_date.asc())
    ).all()

    unpaid_rows = [(inv, ret, int(rem)) for inv, ret, rem in open_receivable_rows if int(rem) > 0]
    overdue_rows = [r for r in unpaid_rows if r[0].due_date is not None and r[0].due_date <= target_date]

    if overdue_rows:
        top_inv, top_ret, top_rem_santim = overdue_rows[0]
        customer_name = top_ret.name if top_ret else "Customer"
        overdue_amt = santim_to_etb(top_rem_santim)
        actions.append(
            ActionItem(
                priority=2,
                category="CREDIT_COLLECTION",
                title=f"Collect Overdue Debt from {customer_name}",
                description=(
                    f"Invoice {top_inv.invoice_number} ({overdue_amt:.2f} ETB remaining) was due on "
                    f"{top_inv.due_date.isoformat()}. Send SMS / Telegram repayment reminder."
                ),
                urgency="HIGH",
            )
        )
    elif unpaid_rows:
        top_inv, top_ret, top_rem_santim = unpaid_rows[0]
        customer_name = top_ret.name if top_ret else "Customer"
        remaining_amt = santim_to_etb(top_rem_santim)
        due_str = top_inv.due_date.isoformat() if top_inv.due_date else "upcoming"
        actions.append(
            ActionItem(
                priority=2,
                category="CREDIT_COLLECTION",
                title=f"Follow Up Open Credit with {customer_name}",
                description=(
                    f"Invoice {top_inv.invoice_number} has {remaining_amt:.2f} ETB remaining balance "
                    f"(due {due_str}). Track repayment progress before due date."
                ),
                urgency="MEDIUM",
            )
        )
    else:
        actions.append(
            ActionItem(
                priority=2,
                category="CREDIT_COLLECTION",
                title="Customer Credit Accounts Current",
                description="No overdue invoices requiring immediate customer collection calls.",
                urgency="INFO",
            )
        )

    # Priority 3: Cash & Digital Liquidity Audit
    if preview.digital_unverified_count > 0:
        actions.append(
            ActionItem(
                priority=3,
                category="LIQUIDITY_AUDIT",
                title="Verify Pending Digital Transfers",
                description=(
                    f"{preview.digital_unverified_count} digital payment(s) lack confirmed bank/telebirr reference codes. "
                    "Reconcile against merchant SMS notifications before opening shift."
                ),
                urgency="HIGH",
            )
        )
    elif preview.expected_cash_santim >= 500000:  # >= 5,000 ETB
        cash_val = santim_to_etb(preview.expected_cash_santim)
        actions.append(
            ActionItem(
                priority=3,
                category="LIQUIDITY_AUDIT",
                title="Bank Drawer Cash Float",
                description=(
                    f"Cash drawer contains {cash_val:.2f} ETB. "
                    "Deposit surplus cash into CBE/Telebirr account to secure shop overnight."
                ),
                urgency="MEDIUM",
            )
        )
    else:
        actions.append(
            ActionItem(
                priority=3,
                category="LIQUIDITY_AUDIT",
                title="Prepare Tomorrow Morning Cash Float",
                description="Ensure standard small-change denomination float is counted and ready for morning trading.",
                urgency="INFO",
            )
        )

    # Priority 4: Expense Control or Void Audit (when triggered)
    if high_expense_flag:
        actions.append(
            ActionItem(
                priority=len(actions) + 1,
                category="LIQUIDITY_AUDIT",
                title="Review Petty Cash Expense Outflows",
                description=(
                    f"Cash expenses reached {cash_expenses_etb:.2f} ETB (>15% of cash inflows). "
                    "Verify paper vouchers and cap discretionary drawer outflows tomorrow."
                ),
                urgency="HIGH",
            )
        )
    if voided_sales_count > 0:
        actions.append(
            ActionItem(
                priority=len(actions) + 1,
                category="LIQUIDITY_AUDIT",
                title="Audit Voided POS Transactions",
                description=(
                    f"{voided_sales_count} POS sale(s) voided today. Confirm returned physical stock "
                    "matches shelf counts before tomorrow's opening shift."
                ),
                urgency="MEDIUM",
            )
        )

    what_to_do_tomorrow = Part3WhatToDoTomorrow(
        prioritized_actions=actions,
        margin_compression_alerts=margin_alerts,
        batch_health_alerts=batch_alerts,
    )

    ed = gregorian_to_ethiopian(target_date)

    return DailyCloseBriefingReport(
        tenant_id=tenant_id,
        shift_date=target_date,
        ethiopian_date_am=ed.formatted_am,
        ethiopian_date_bilingual=ed.to_bilingual(target_date),
        what_happened=what_happened,
        why_it_happened=why_it_happened,
        what_to_do_tomorrow=what_to_do_tomorrow,
    )
