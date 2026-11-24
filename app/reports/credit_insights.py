"""
app/reports/credit_insights.py

Business Intelligence & Decision Support service for customer credit analysis.
Read-only queries to evaluate payment velocity, recovery rates, overdue risk tiers,
and actionable next steps for Ethiopian SME merchants.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kernel.enums import InvoiceState, MatchState
from app.kernel.models import Invoice, PaymentMatch, Retailer
from app.kernel.money import santim_to_etb
from app.kernel.tenant import set_tenant


@dataclass
class CreditInsightsReport:
    retailer_id: uuid.UUID
    retailer_name: str
    total_credit_extended_santim: int
    total_repaid_santim: int
    current_outstanding_santim: int
    recovery_rate_percent: float
    overdue_invoices_count: int
    risk_tier: str  # 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
    next_recommended_action: str

    @property
    def total_credit_extended_etb(self) -> float:
        return santim_to_etb(self.total_credit_extended_santim)

    @property
    def total_repaid_etb(self) -> float:
        return santim_to_etb(self.total_repaid_santim)

    @property
    def current_outstanding_etb(self) -> float:
        return santim_to_etb(self.current_outstanding_santim)


def compute_credit_insights(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    retailer_id: uuid.UUID,
    as_of: date | None = None,
) -> CreditInsightsReport:
    """
    Computes read-only credit intelligence and risk tier for a customer.
    Never modifies state.
    """
    set_tenant(session, tenant_id)
    today = as_of or datetime.now(timezone.utc).date()

    retailer = session.execute(
        select(Retailer).where(
            Retailer.id == retailer_id,
            Retailer.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()

    if not retailer:
        raise ValueError(f"Retailer {retailer_id} not found.")

    # 1. Total credit extended (all non-void invoices)
    total_extended_santim = int(
        session.execute(
            select(func.coalesce(func.sum(Invoice.amount_santim), 0)).where(
                Invoice.tenant_id == tenant_id,
                Invoice.retailer_id == retailer_id,
                Invoice.state != InvoiceState.VOID.value,
            )
        ).scalar_one()
    )

    # 2. Total confirmed repayments
    total_repaid_santim = int(
        session.execute(
            select(func.coalesce(func.sum(PaymentMatch.matched_santim), 0))
            .join(Invoice, PaymentMatch.invoice_id == Invoice.id)
            .where(
                PaymentMatch.tenant_id == tenant_id,
                Invoice.retailer_id == retailer_id,
                PaymentMatch.state == MatchState.CONFIRMED.value,
                Invoice.state != InvoiceState.VOID.value,
            )
        ).scalar_one()
    )

    # 3. Active open/partially-paid invoices
    active_invoices = session.execute(
        select(Invoice).where(
            Invoice.tenant_id == tenant_id,
            Invoice.retailer_id == retailer_id,
            Invoice.state.in_([InvoiceState.OPEN.value, InvoiceState.PARTIALLY_PAID.value, InvoiceState.DISPUTED.value]),
        )
    ).scalars().all()

    inv_ids = [inv.id for inv in active_invoices]
    paid_map: dict[uuid.UUID, int] = {}
    if inv_ids:
        rows = session.execute(
            select(
                PaymentMatch.invoice_id,
                func.coalesce(func.sum(PaymentMatch.matched_santim), 0),
            )
            .where(
                PaymentMatch.tenant_id == tenant_id,
                PaymentMatch.invoice_id.in_(inv_ids),
                PaymentMatch.state == MatchState.CONFIRMED.value,
            )
            .group_by(PaymentMatch.invoice_id)
        ).all()
        paid_map = {r[0]: int(r[1]) for r in rows}

    current_outstanding = 0
    overdue_count = 0
    max_overdue_days = 0

    for inv in active_invoices:
        paid = paid_map.get(inv.id, 0)
        rem = inv.amount_santim - paid
        if rem > 0:
            current_outstanding += rem
            if inv.due_date < today:
                overdue_count += 1
                days = (today - inv.due_date).days
                if days > max_overdue_days:
                    max_overdue_days = days

    # 4. Recovery rate
    if total_extended_santim > 0:
        recovery_rate = round((total_repaid_santim / total_extended_santim) * 100.0, 2)
    else:
        recovery_rate = 100.0

    # 5. Risk Tier & Recommendations
    if overdue_count > 0 and max_overdue_days > 30:
        risk_tier = "CRITICAL"
        recommendation = "Halt new credit. Require full settlement of overdue balance before next delivery."
    elif overdue_count > 0:
        risk_tier = "HIGH"
        recommendation = f"Follow up promptly on {overdue_count} overdue invoice(s) ({max_overdue_days} days overdue)."
    elif current_outstanding > 0 and recovery_rate < 50.0:
        risk_tier = "MEDIUM"
        recommendation = "Monitor repayment closely; collect partial settlement on next order."
    else:
        risk_tier = "LOW"
        recommendation = "Healthy credit standing. Eligible for standard credit terms."

    return CreditInsightsReport(
        retailer_id=retailer.id,
        retailer_name=retailer.name,
        total_credit_extended_santim=total_extended_santim,
        total_repaid_santim=total_repaid_santim,
        current_outstanding_santim=current_outstanding,
        recovery_rate_percent=recovery_rate,
        overdue_invoices_count=overdue_count,
        risk_tier=risk_tier,
        next_recommended_action=recommendation,
    )
