"""
app/reports/pos_shift_intelligence.py

Business Intelligence & Decision Support service for Point of Sale (POS) operations.
Read-only queries to summarize:
  - Daily tender mix: Cash vs Telebirr vs CBE vs Credit (in ETB and percentage share).
  - Top-selling SKUs and products today.
  - Low-stock reorder alerts triggered by sales velocity.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.kernel.enums import InvoiceState, MatchState
from app.kernel.models import Event, Invoice, InvoiceItem, PaymentLine, PaymentMatch, Product, StockLevel
from app.kernel.money import santim_to_etb
from app.kernel.tenant import set_tenant


@dataclass
class TenderShare:
    payment_method: str
    total_etb: float
    percentage_share: float


@dataclass
class TopSKUItem:
    product_id: uuid.UUID
    sku: str
    name: str
    units_sold: int
    revenue_etb: float


@dataclass
class StockVelocityAlert:
    product_id: uuid.UUID
    sku: str
    name: str
    on_hand: int
    min_stock_level: int
    urgency: str  # 'CRITICAL' | 'WARNING'
    recommendation: str


@dataclass
class POSShiftReport:
    shift_date: date
    tenant_id: uuid.UUID
    total_sales_etb: float
    total_transactions: int
    tender_breakdown: list[TenderShare]
    top_selling_skus: list[TopSKUItem]
    stock_alerts: list[StockVelocityAlert]


def compute_pos_shift_intelligence(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    shift_date: date | None = None,
) -> POSShiftReport:
    """
    Computes read-only daily POS shift intelligence.
    Never mutates database state.
    """
    set_tenant(session, tenant_id)
    today = shift_date or datetime.now(timezone.utc).date()
    day_start = datetime.combine(today, time.min, tzinfo=timezone.utc)
    day_end = datetime.combine(today, time.max, tzinfo=timezone.utc)

    # 1. Fetch all POS invoices for today
    invoices = session.execute(
        select(Invoice).where(
            Invoice.tenant_id == tenant_id,
            Invoice.invoice_number.like("INV-POS-%"),
            Invoice.created_at >= day_start,
            Invoice.created_at <= day_end,
            Invoice.state != InvoiceState.VOID.value,
        )
    ).scalars().all()

    total_sales_santim = sum(inv.amount_santim for inv in invoices)
    total_tx_count = len(invoices)

    # 2. Compute Tender Mix
    # Invoices have associated PaymentMatch -> PaymentLine for cash/telebirr/cbe, and the remainder is credit
    cash_santim = 0
    telebirr_santim = 0
    cbe_santim = 0
    boa_santim = 0

    inv_ids = [inv.id for inv in invoices]
    if inv_ids:
        matches = session.execute(
            select(PaymentMatch, PaymentLine)
            .join(PaymentLine, PaymentMatch.payment_line_id == PaymentLine.id)
            .where(
                PaymentMatch.tenant_id == tenant_id,
                PaymentMatch.invoice_id.in_(inv_ids),
                PaymentMatch.state == MatchState.CONFIRMED.value,
            )
        ).all()

        for match, line in matches:
            ref = (line.source_ref or "").lower()
            if "cash" in ref:
                cash_santim += match.matched_santim
            elif "telebirr" in ref or "tb" in ref:
                telebirr_santim += match.matched_santim
            elif "boa" in ref or "abyssinia" in ref:
                boa_santim += match.matched_santim
            elif "cbe" in ref:
                cbe_santim += match.matched_santim

    paid_digital_cash = cash_santim + telebirr_santim + cbe_santim + boa_santim
    credit_santim = max(0, total_sales_santim - paid_digital_cash)

    def calc_pct(amt: int) -> float:
        return round((amt / total_sales_santim) * 100.0, 1) if total_sales_santim > 0 else 0.0

    tender_breakdown = [
        TenderShare("Cash", santim_to_etb(cash_santim), calc_pct(cash_santim)),
        TenderShare("Telebirr", santim_to_etb(telebirr_santim), calc_pct(telebirr_santim)),
        TenderShare("CBE Birr", santim_to_etb(cbe_santim), calc_pct(cbe_santim)),
        TenderShare("BOA", santim_to_etb(boa_santim), calc_pct(boa_santim)),
        TenderShare("Customer Credit", santim_to_etb(credit_santim), calc_pct(credit_santim)),
    ]

    # 3. Top Selling SKUs Today
    top_skus: list[TopSKUItem] = []
    if inv_ids:
        item_rows = session.execute(
            select(
                InvoiceItem.product_id,
                func.sum(InvoiceItem.quantity).label("units"),
                func.sum(InvoiceItem.subtotal_santim).label("rev_santim"),
            )
            .where(
                InvoiceItem.tenant_id == tenant_id,
                InvoiceItem.invoice_id.in_(inv_ids),
            )
            .group_by(InvoiceItem.product_id)
            .order_by(desc("units"))
            .limit(10)
        ).all()

        for pid, units, rev in item_rows:
            prod = session.execute(
                select(Product).where(Product.tenant_id == tenant_id, Product.id == pid)
            ).scalar_one_or_none()
            if prod:
                top_skus.append(
                    TopSKUItem(
                        product_id=pid,
                        sku=prod.sku,
                        name=prod.name,
                        units_sold=int(units),
                        revenue_etb=santim_to_etb(int(rev)),
                    )
                )

    # 4. Stock Velocity Alerts (Products with stock <= min_stock_level)
    alerts: list[StockVelocityAlert] = []
    prods_with_levels = session.execute(
        select(
            Product,
            func.coalesce(func.sum(StockLevel.quantity_on_hand), 0).label("on_hand"),
        )
        .outerjoin(StockLevel, Product.id == StockLevel.product_id)
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id)
    ).all()

    for p, on_hand in prods_with_levels:
        on_hand_qty = int(on_hand)
        if on_hand_qty <= p.min_stock_level:
            urgency = "CRITICAL" if on_hand_qty == 0 else "WARNING"
            recommendation = (
                f"Stock depleted! Reorder immediately to avoid lost sales."
                if on_hand_qty == 0
                else f"Stock ({on_hand_qty} {p.base_uom}) at/below minimum ({p.min_stock_level}). Order replenishment."
            )
            alerts.append(
                StockVelocityAlert(
                    product_id=p.id,
                    sku=p.sku,
                    name=p.name,
                    on_hand=on_hand_qty,
                    min_stock_level=p.min_stock_level,
                    urgency=urgency,
                    recommendation=recommendation,
                )
            )

    return POSShiftReport(
        shift_date=today,
        tenant_id=tenant_id,
        total_sales_etb=santim_to_etb(total_sales_santim),
        total_transactions=total_tx_count,
        tender_breakdown=tender_breakdown,
        top_selling_skus=top_skus,
        stock_alerts=alerts[:10],
    )
