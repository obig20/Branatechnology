"""
app/kernel/daily_close.py

Domain service for End-of-Day Daily Close reconciliation, cash drawer balancing,
and period closure.
Enforces:
  - Rule 1: Integer Santim Math (BigInteger, never float).
  - Rule 2: Evidence Ladder (L2 verified digital vs L3 cash).
  - Rule 3 & 8: Multi-tenant RLS isolation (set_tenant).
  - Rule 4: Append-only audit logging (daily_close.completed).
  - Double-close protection & Single-day lock per tenant.
  - RBAC variance approval threshold (5,000 santim / 50.00 ETB).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.kernel.enums import EvidenceLevel, InvoiceState, MatchState, PaymentState
from app.kernel.events import append_event
from app.kernel.expenses import list_cash_expenses
from app.kernel.models import Event, Invoice, PaymentLine, PaymentMatch
from app.kernel.money import santim_to_etb, validate_santim
from app.kernel.tenant import set_tenant

LARGE_VARIANCE_THRESHOLD_SANTIM = 5000  # 50.00 ETB


class DailyCloseValidationError(ValueError):
    """Raised when closeout parameters are invalid."""


class DailyCloseAlreadyCompletedError(ValueError):
    """Raised when attempting to submit a closeout for an already-closed date."""


class DailyCloseVarianceApprovalRequiredError(PermissionError):
    """Raised when variance exceeds threshold and actor lacks Manager/Owner privilege."""


@dataclass
class DailyClosePreview:
    shift_date: date
    tenant_id: uuid.UUID
    expected_cash_santim: int
    expected_telebirr_santim: int
    expected_cbe_santim: int
    digital_l2_verified_count: int
    digital_unverified_count: int
    credit_issued_santim: int
    credit_repaid_santim: int
    net_receivables_delta_santim: int
    gross_sales_santim: int
    is_already_closed: bool
    closed_at: datetime | None = None
    existing_variance_santim: int | None = None
    cash_inflows_santim: int = 0
    total_expenses_santim: int = 0
    voided_cash_refunds_santim: int = 0
    expense_breakdown_santim: dict[str, int] | None = None
    expected_boa_santim: int = 0


@dataclass
class DailyCloseResult:
    closeout_id: uuid.UUID
    tenant_id: uuid.UUID
    shift_date: date
    expected_cash_santim: int
    counted_cash_santim: int
    cash_variance_santim: int
    expected_telebirr_santim: int
    expected_cbe_santim: int
    credit_issued_santim: int
    credit_repaid_santim: int
    net_receivables_delta_santim: int
    variance_reason_note: str | None
    closed_by: uuid.UUID
    closed_at: datetime
    total_expenses_santim: int = 0
    voided_cash_refunds_santim: int = 0
    expected_boa_santim: int = 0


def get_daily_close_preview(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    shift_date: date,
) -> DailyClosePreview:
    """
    Computes expected cash, digital transfers, and credit activity for a given date.
    Strictly read-only; never mutates ledger state.
    """
    set_tenant(session, tenant_id)

    day_start = datetime.combine(shift_date, time.min, tzinfo=timezone.utc)
    day_end = datetime.combine(shift_date, time.max, tzinfo=timezone.utc)

    # 1. Check existing closeout event for this shift_date
    existing_events = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "daily_close.completed",
        ).order_by(Event.created_at.desc())
    ).scalars().all()

    existing_event = None
    for ev in existing_events:
        if ev.payload.get("shift_date") == shift_date.isoformat():
            existing_event = ev
            break

    # 2. Fetch all confirmed PaymentLines for this date
    payment_lines = session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_id,
            PaymentLine.value_date == shift_date,
            PaymentLine.state == PaymentState.CONFIRMED.value,
        )
    ).scalars().all()

    cash_santim = 0
    telebirr_santim = 0
    cbe_santim = 0
    boa_santim = 0
    l2_count = 0
    unverified_count = 0

    for pl in payment_lines:
        ref_text = (pl.source_ref or "").upper()
        if "CASH" in ref_text:
            cash_santim += pl.amount_santim
        elif "TELEBIRR" in ref_text or "TB" in ref_text:
            telebirr_santim += pl.amount_santim
            if pl.evidence_level == EvidenceLevel.L2.value:
                l2_count += 1
            else:
                unverified_count += 1
        elif "BOA" in ref_text or "ABYSSINIA" in ref_text:
            boa_santim += pl.amount_santim
            if pl.evidence_level == EvidenceLevel.L2.value:
                l2_count += 1
            else:
                unverified_count += 1
        elif "CBE" in ref_text:
            cbe_santim += pl.amount_santim
            if pl.evidence_level == EvidenceLevel.L2.value:
                l2_count += 1
            else:
                unverified_count += 1
        else:
            # Fallback to cash if not specified
            cash_santim += pl.amount_santim

    # 3. Credit Invoices Issued Today
    invoices = session.execute(
        select(Invoice).where(
            Invoice.tenant_id == tenant_id,
            Invoice.issued_date == shift_date,
            Invoice.state != InvoiceState.VOID.value,
        )
    ).scalars().all()

    gross_sales_santim = sum(inv.amount_santim for inv in invoices)

    # Total non-credit immediate payments matched against today's invoices (exclude same-day REPAY-% credit repayments)
    inv_ids = [inv.id for inv in invoices]
    matched_today_on_invoices = 0
    if inv_ids:
        matches = session.execute(
            select(func.coalesce(func.sum(PaymentMatch.matched_santim), 0))
            .join(PaymentLine, PaymentLine.id == PaymentMatch.payment_line_id)
            .where(
                PaymentMatch.tenant_id == tenant_id,
                PaymentMatch.invoice_id.in_(inv_ids),
                PaymentMatch.state == MatchState.CONFIRMED.value,
                or_(PaymentLine.source_ref.is_(None), ~PaymentLine.source_ref.like("REPAY-%")),
            )
        ).scalar_one()
        matched_today_on_invoices = int(matches)

    # Net credit issued = total invoices - immediate payments
    credit_issued_santim = max(0, gross_sales_santim - matched_today_on_invoices)

    # Credit Repayments collected today
    repayment_lines = session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_id,
            PaymentLine.value_date == shift_date,
            PaymentLine.source_ref.like("REPAY-%"),
            PaymentLine.state == PaymentState.CONFIRMED.value,
        )
    ).scalars().all()

    credit_repaid_santim = sum(pl.amount_santim for pl in repayment_lines)
    net_receivables_delta = credit_issued_santim - credit_repaid_santim

    # 4. Cash Expenses & Prior-Day Cash Void Refunds
    _exp_items, total_expenses_santim, expense_breakdown_santim = list_cash_expenses(
        session, tenant_id=tenant_id, shift_date=shift_date
    )

    void_events = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "pos.sale_voided",
        )
    ).scalars().all()
    prior_day_void_cash_refunds_santim = 0
    for vev in void_events:
        if vev.payload.get("void_date") == shift_date.isoformat() and vev.payload.get("issued_date") != shift_date.isoformat():
            prior_day_void_cash_refunds_santim += int(vev.payload.get("cash_refund_santim", 0))

    net_expected_cash_santim = cash_santim - total_expenses_santim - prior_day_void_cash_refunds_santim

    return DailyClosePreview(
        shift_date=shift_date,
        tenant_id=tenant_id,
        expected_cash_santim=net_expected_cash_santim,
        expected_telebirr_santim=telebirr_santim,
        expected_cbe_santim=cbe_santim,
        digital_l2_verified_count=l2_count,
        digital_unverified_count=unverified_count,
        credit_issued_santim=credit_issued_santim,
        credit_repaid_santim=credit_repaid_santim,
        net_receivables_delta_santim=net_receivables_delta,
        gross_sales_santim=gross_sales_santim,
        is_already_closed=existing_event is not None,
        closed_at=existing_event.created_at if existing_event else None,
        existing_variance_santim=existing_event.payload.get("cash_variance_santim") if existing_event else None,
        cash_inflows_santim=cash_santim,
        total_expenses_santim=total_expenses_santim,
        voided_cash_refunds_santim=prior_day_void_cash_refunds_santim,
        expense_breakdown_santim=expense_breakdown_santim,
        expected_boa_santim=boa_santim,
    )


def submit_daily_close(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    user_role: str,
    idempotency_key: str,
    shift_date: date,
    counted_cash_santim: int,
    variance_reason_note: str | None = None,
    allow_reopen: bool = False,
) -> DailyCloseResult:
    """
    Submits and locks the Daily Close reconciliation for a given date.
    Calculates exact integer santim variance, enforces RBAC on large variances,
    and appends a daily_close.completed event.
    """
    set_tenant(session, tenant_id)

    clean_idemp = idempotency_key.strip()
    if not clean_idemp:
        raise DailyCloseValidationError("Idempotency key is required.")

    validated_counted = validate_santim(counted_cash_santim, allow_zero=True)

    # 1. Preview current expected numbers
    preview = get_daily_close_preview(session, tenant_id=tenant_id, shift_date=shift_date)

    # 2. Check if already closed
    if preview.is_already_closed:
        if not allow_reopen:
            raise DailyCloseAlreadyCompletedError(
                f"Daily Close for {shift_date.isoformat()} is already completed."
            )
        if user_role.lower() not in ("owner", "admin"):
            raise PermissionError("Only an Owner can reopen an already-closed day.")

    # 3. Calculate Variance
    variance_santim = validated_counted - preview.expected_cash_santim

    # 4. RBAC Threshold: variance > 50 ETB (5000 santim) requires manager or owner
    if abs(variance_santim) > LARGE_VARIANCE_THRESHOLD_SANTIM:
        if user_role.lower() not in ("manager", "owner", "admin"):
            raise DailyCloseVarianceApprovalRequiredError(
                f"Cash variance of {variance_santim / 100:.2f} ETB exceeds the 50.00 ETB limit. "
                "Manager or Owner approval is required."
            )
        if not variance_reason_note or not variance_reason_note.strip():
            raise DailyCloseValidationError(
                "A variance explanation note is required for variances exceeding 50.00 ETB."
            )

    closeout_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)

    # 5. Append-only Event (Rule 4)
    append_event(
        session,
        tenant_id=tenant_id,
        event_type="daily_close.completed",
        aggregate_type="daily_close",
        aggregate_id=closeout_id,
        actor_id=user_id,
        payload={
            "closeout_id": str(closeout_id),
            "shift_date": shift_date.isoformat(),
            "idempotency_key": clean_idemp,
            "expected_cash_santim": preview.expected_cash_santim,
            "counted_cash_santim": validated_counted,
            "cash_variance_santim": variance_santim,
            "expected_telebirr_santim": preview.expected_telebirr_santim,
            "expected_cbe_santim": preview.expected_cbe_santim,
            "expected_boa_santim": preview.expected_boa_santim,
            "digital_l2_verified_count": preview.digital_l2_verified_count,
            "digital_unverified_count": preview.digital_unverified_count,
            "credit_issued_santim": preview.credit_issued_santim,
            "credit_repaid_santim": preview.credit_repaid_santim,
            "net_receivables_delta_santim": preview.net_receivables_delta_santim,
            "gross_sales_santim": preview.gross_sales_santim,
            "total_expenses_santim": preview.total_expenses_santim,
            "voided_cash_refunds_santim": preview.voided_cash_refunds_santim,
            "variance_reason_note": variance_reason_note.strip() if variance_reason_note else None,
            "closed_by_role": user_role,
        },
    )

    return DailyCloseResult(
        closeout_id=closeout_id,
        tenant_id=tenant_id,
        shift_date=shift_date,
        expected_cash_santim=preview.expected_cash_santim,
        counted_cash_santim=validated_counted,
        cash_variance_santim=variance_santim,
        expected_telebirr_santim=preview.expected_telebirr_santim,
        expected_cbe_santim=preview.expected_cbe_santim,
        credit_issued_santim=preview.credit_issued_santim,
        credit_repaid_santim=preview.credit_repaid_santim,
        net_receivables_delta_santim=preview.net_receivables_delta_santim,
        variance_reason_note=variance_reason_note,
        closed_by=user_id,
        closed_at=now_utc,
        total_expenses_santim=preview.total_expenses_santim,
        voided_cash_refunds_santim=preview.voided_cash_refunds_santim,
        expected_boa_santim=preview.expected_boa_santim,
    )
