"""
app/kernel/credits.py

Domain service for in-person customer credit settlements and repayments.
Enforces:
  - Rule 1: Integer Santim Math (BigInteger, never float).
  - Rule 2: Evidence Ladder (L2/L3 for verified counter/digital collection).
  - Rule 3 & 8: Multi-tenant RLS isolation (set_tenant).
  - Rule 4: Append-only audit logging (credit.repayment_recorded).
  - Idempotency: Duplicate idempotency_key triggers DuplicateRepaymentError.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kernel.digital_verification import (
    DuplicatePaymentReferenceError,
    InvalidReceiptError,
    extract_canonical_reference,
    find_existing_digital_reference,
    flag_duplicate_digital_reference,
)
from app.kernel.enums import EvidenceLevel, InvoiceState, MatchState, MatchTier, PaymentState
from app.kernel.events import append_event
from app.kernel.models import Event, Invoice, PaymentLine, PaymentMatch, Retailer
from app.kernel.money import validate_santim
from app.kernel.tenant import set_tenant


class DuplicateRepaymentError(ValueError):
    """Raised when an idempotency key has already been used for this tenant."""


class RetailerNotFoundError(ValueError):
    """Raised when the specified customer/retailer is not found."""


class InvalidRepaymentError(ValueError):
    """Raised when repayment parameters are invalid (e.g. non-positive amount)."""


@dataclass
class InvoiceAllocation:
    invoice_id: uuid.UUID
    invoice_number: str
    allocated_santim: int
    remaining_santim: int
    state: str


@dataclass
class RepaymentResult:
    repayment_id: uuid.UUID
    tenant_id: uuid.UUID
    retailer_id: uuid.UUID
    retailer_name: str
    amount_santim: int
    payment_method: str
    idempotency_key: str
    reference: str | None
    allocations: list[InvoiceAllocation]
    total_customer_outstanding_santim: int
    recorded_at: datetime
    evidence_level: str = EvidenceLevel.L3.value


def record_credit_repayment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    retailer_id: uuid.UUID,
    amount_santim: int,
    payment_method: str,
    idempotency_key: str,
    reference: str | None = None,
    notes: str | None = None,
    payment_date: date | None = None,
    pending_verification: bool = False,
) -> RepaymentResult:
    """
    Record an in-person customer credit repayment.
    Applies repayment across the customer's open/partially-paid invoices in FIFO order.
    """
    set_tenant(session, tenant_id)
    validated_amount = validate_santim(amount_santim)

    clean_idempotency = idempotency_key.strip()
    if not clean_idempotency:
        raise InvalidRepaymentError("Idempotency key cannot be empty.")

    # 1. Idempotency check via row_key
    row_key = f"repay_{clean_idempotency}"
    existing_line = session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_id,
            PaymentLine.row_key == row_key,
        )
    ).scalar_one_or_none()

    if existing_line:
        raise DuplicateRepaymentError(
            f"Repayment with idempotency key '{clean_idempotency}' was already processed."
        )

    # 2. Check Retailer
    retailer = session.execute(
        select(Retailer).where(
            Retailer.id == retailer_id,
            Retailer.tenant_id == tenant_id,
        )
    ).scalar_one_or_none()
    if not retailer:
        raise RetailerNotFoundError(f"Customer {retailer_id} not found.")

    today_date = payment_date or datetime.now(timezone.utc).date()
    now_utc = datetime.now(timezone.utc)
    clean_method = payment_method.strip().lower()

    is_digital = clean_method in (
        "telebirr",
        "tb",
        "cbe",
        "cbe_birr",
        "cbebirr",
        "bank",
        "boa",
        "abyssinia",
        "bank_of_abyssinia",
    )
    if clean_method in ("telebirr", "tb"):
        norm_method = "telebirr"
    elif clean_method in ("boa", "abyssinia", "bank_of_abyssinia"):
        norm_method = "boa"
    elif clean_method in ("cbe", "cbe_birr", "cbebirr", "bank"):
        norm_method = "cbe"
    else:
        norm_method = clean_method

    clean_ref: str | None = None
    if reference and reference.strip():
        if is_digital:
            try:
                clean_ref, _prov, _ = extract_canonical_reference(reference, fallback_provider=norm_method)
            except InvalidReceiptError as exc:
                raise InvalidRepaymentError(str(exc)) from exc
        else:
            clean_ref = reference.strip()

    if is_digital and clean_ref:
        existing_ref = find_existing_digital_reference(session, tenant_id=tenant_id, reference=clean_ref)
        if existing_ref:
            msg = flag_duplicate_digital_reference(
                session,
                tenant_id=tenant_id,
                user_id=user_id,
                reference=clean_ref,
                existing_line=existing_ref,
                source="credit_repayment",
            )
            raise DuplicatePaymentReferenceError(msg)

    # Evidence Level: L4 if digital without verified reference or pending_verification,
    # L2 if digital transfer reference provided (Telebirr/CBE/BOA), else L3 (counter cashier collection)
    if is_digital:
        evidence = (
            EvidenceLevel.L4.value
            if (not clean_ref or pending_verification)
            else EvidenceLevel.L2.value
        )
    else:
        evidence = EvidenceLevel.L3.value

    # 3. Create PaymentLine
    payment_line = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        source_ref=f"REPAY-{norm_method.upper()}-{clean_ref or clean_idempotency[:8]}",
        row_key=row_key,
        amount_santim=validated_amount,
        value_date=today_date,
        counterparty_name=retailer.name,
        raw_reference=clean_ref or notes or f"Customer repayment via {norm_method}",
        evidence_level=evidence,
        state=PaymentState.CONFIRMED.value,
        is_previously_reversed=False,
        created_at=now_utc,
    )
    session.add(payment_line)
    session.flush()

    # 4. Fetch customer's open and partially-paid invoices ordered by due_date ASC, created_at ASC
    invoices = session.execute(
        select(Invoice)
        .where(
            Invoice.tenant_id == tenant_id,
            Invoice.retailer_id == retailer_id,
            Invoice.state.in_([InvoiceState.OPEN.value, InvoiceState.PARTIALLY_PAID.value]),
        )
        .order_by(Invoice.due_date.asc(), Invoice.created_at.asc())
    ).scalars().all()

    # Compute current remaining balances for these invoices
    inv_ids = [inv.id for inv in invoices]
    paid_map: dict[uuid.UUID, int] = {}
    if inv_ids:
        paid_rows = session.execute(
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
        paid_map = {row[0]: int(row[1]) for row in paid_rows}

    allocations: list[InvoiceAllocation] = []
    remaining_payment = validated_amount

    for inv in invoices:
        if remaining_payment <= 0:
            break

        already_paid = paid_map.get(inv.id, 0)
        inv_remaining = inv.amount_santim - already_paid
        if inv_remaining <= 0:
            inv.state = InvoiceState.SETTLED.value
            continue

        allocated = min(remaining_payment, inv_remaining)
        remaining_payment -= allocated
        new_inv_remaining = inv_remaining - allocated

        match = PaymentMatch(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            payment_line_id=payment_line.id,
            invoice_id=inv.id,
            matched_santim=allocated,
            tier=MatchTier.TIER_A.value,
            state=MatchState.CONFIRMED.value,
            confirmed_by=user_id,
            confirmed_at=now_utc,
            created_at=now_utc,
        )
        session.add(match)

        if new_inv_remaining == 0:
            inv.state = InvoiceState.SETTLED.value
        else:
            inv.state = InvoiceState.PARTIALLY_PAID.value

        allocations.append(
            InvoiceAllocation(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                allocated_santim=allocated,
                remaining_santim=new_inv_remaining,
                state=inv.state,
            )
        )

    # 5. Calculate new total outstanding balance for this customer
    all_active_invoices = session.execute(
        select(Invoice).where(
            Invoice.tenant_id == tenant_id,
            Invoice.retailer_id == retailer_id,
            Invoice.state.in_([InvoiceState.OPEN.value, InvoiceState.PARTIALLY_PAID.value]),
        )
    ).scalars().all()

    active_inv_ids = [inv.id for inv in all_active_invoices]
    total_outstanding = 0
    if active_inv_ids:
        all_paid_rows = session.execute(
            select(
                PaymentMatch.invoice_id,
                func.coalesce(func.sum(PaymentMatch.matched_santim), 0),
            )
            .where(
                PaymentMatch.tenant_id == tenant_id,
                PaymentMatch.invoice_id.in_(active_inv_ids),
                PaymentMatch.state == MatchState.CONFIRMED.value,
            )
            .group_by(PaymentMatch.invoice_id)
        ).all()
        all_paid_map = {row[0]: int(row[1]) for row in all_paid_rows}
        for inv in all_active_invoices:
            rem = inv.amount_santim - all_paid_map.get(inv.id, 0)
            if rem > 0:
                total_outstanding += rem

    # 6. Append-only event (Rule 4)
    append_event(
        session,
        tenant_id=tenant_id,
        event_type="credit.repayment_recorded",
        aggregate_type="retailer",
        aggregate_id=retailer.id,
        actor_id=user_id,
        payload={
            "repayment_id": str(payment_line.id),
            "amount_santim": validated_amount,
            "payment_method": clean_method,
            "idempotency_key": clean_idempotency,
            "reference": reference,
            "allocated_count": len(allocations),
            "allocations": [
                {
                    "invoice_id": str(a.invoice_id),
                    "invoice_number": a.invoice_number,
                    "allocated_santim": a.allocated_santim,
                    "remaining_santim": a.remaining_santim,
                    "state": a.state,
                }
                for a in allocations
            ],
            "remaining_unallocated_santim": remaining_payment,
            "customer_outstanding_santim": total_outstanding,
        },
    )

    return RepaymentResult(
        repayment_id=payment_line.id,
        tenant_id=tenant_id,
        retailer_id=retailer_id,
        retailer_name=retailer.name,
        amount_santim=validated_amount,
        payment_method=norm_method,
        idempotency_key=clean_idempotency,
        reference=clean_ref,
        allocations=allocations,
        total_customer_outstanding_santim=total_outstanding,
        recorded_at=now_utc,
        evidence_level=evidence,
    )
