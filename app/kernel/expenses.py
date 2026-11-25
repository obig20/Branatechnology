"""
app/kernel/expenses.py

Domain service for Daily Cash Expenses / Petty Cash Outflows (ወጪዎች).
Enforces:
  - Rule 1: Integer Santim Math (BigInteger, never float).
  - Rule 3 & 8: Forced PostgreSQL Multi-Tenant RLS isolation (set_tenant).
  - Rule 4: Append-only audit logging (expense.recorded).
  - Offline idempotency via client-generated UUID idempotency_key.
  - RBAC: Cashiers capped at 100,000 santim (1,000.00 ETB); Owner/Manager unlimited.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kernel.events import append_event
from app.kernel.models import Event
from app.kernel.money import santim_to_etb, validate_santim
from app.kernel.tenant import set_tenant

ALLOWED_EXPENSE_CATEGORIES = frozenset({
    "transport",
    "utilities",
    "supplies",
    "staff_allowance",
    "supplier_cash",
    "other",
})

CASHIER_MAX_EXPENSE_SANTIM = 100_000  # 1,000.00 ETB


class ExpenseValidationError(ValueError):
    """Raised when cash expense inputs are invalid."""


class ExpensePermissionError(PermissionError):
    """Raised when an expense exceeds the actor's role limit."""


@dataclass(frozen=True)
class CashExpenseResult:
    expense_id: uuid.UUID
    tenant_id: uuid.UUID
    shift_date: date
    amount_santim: int
    amount_etb: float
    category: str
    note: str
    reference: str | None
    idempotency_key: str
    recorded_by: uuid.UUID
    recorded_at: datetime
    is_idempotent_replay: bool = False


def record_cash_expense(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    user_role: str,
    idempotency_key: str,
    amount_santim: int,
    category: str,
    note: str,
    reference: str | None = None,
    expense_date: date | None = None,
) -> CashExpenseResult:
    """Records a petty cash / drawer outflow in integer santim with RBAC and idempotency."""
    set_tenant(session, tenant_id)

    clean_idemp = idempotency_key.strip()
    if not clean_idemp:
        raise ExpenseValidationError("Idempotency key is required.")

    clean_cat = category.strip().lower()
    if clean_cat not in ALLOWED_EXPENSE_CATEGORIES:
        raise ExpenseValidationError(
            f"Invalid expense category '{category}'. Allowed: {sorted(ALLOWED_EXPENSE_CATEGORIES)}"
        )

    clean_note = note.strip()
    if not clean_note:
        raise ExpenseValidationError("Expense note/description is required.")

    validated_santim = validate_santim(amount_santim, allow_zero=False)

    if validated_santim > CASHIER_MAX_EXPENSE_SANTIM and user_role.lower() not in ("owner", "manager", "admin"):
        raise ExpensePermissionError(
            f"Expense of {santim_to_etb(validated_santim):,.2f} ETB exceeds Cashier limit "
            f"({santim_to_etb(CASHIER_MAX_EXPENSE_SANTIM):,.2f} ETB). Owner or Manager approval required."
        )

    # Idempotency check in append-only expense events
    existing_events = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "expense.recorded",
        ).order_by(Event.created_at.desc())
    ).scalars().all()

    for ev in existing_events:
        if ev.payload.get("idempotency_key") == clean_idemp:
            amt = int(ev.payload["amount_santim"])
            return CashExpenseResult(
                expense_id=uuid.UUID(ev.payload["expense_id"]),
                tenant_id=tenant_id,
                shift_date=date.fromisoformat(ev.payload["shift_date"]),
                amount_santim=amt,
                amount_etb=santim_to_etb(amt),
                category=ev.payload["category"],
                note=ev.payload["note"],
                reference=ev.payload.get("reference"),
                idempotency_key=clean_idemp,
                recorded_by=ev.actor_id or user_id,
                recorded_at=ev.created_at,
                is_idempotent_replay=True,
            )

    now_utc = datetime.now(timezone.utc)
    target_date = expense_date or now_utc.date()
    expense_id = uuid.uuid4()
    clean_ref = reference.strip() if reference and reference.strip() else None

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="expense.recorded",
        aggregate_type="expense",
        aggregate_id=expense_id,
        actor_id=user_id,
        payload={
            "expense_id": str(expense_id),
            "shift_date": target_date.isoformat(),
            "amount_santim": validated_santim,
            "category": clean_cat,
            "note": clean_note,
            "reference": clean_ref,
            "idempotency_key": clean_idemp,
            "recorded_by_role": user_role,
        },
    )

    return CashExpenseResult(
        expense_id=expense_id,
        tenant_id=tenant_id,
        shift_date=target_date,
        amount_santim=validated_santim,
        amount_etb=santim_to_etb(validated_santim),
        category=clean_cat,
        note=clean_note,
        reference=clean_ref,
        idempotency_key=clean_idemp,
        recorded_by=user_id,
        recorded_at=now_utc,
        is_idempotent_replay=False,
    )


def list_cash_expenses(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    shift_date: date,
) -> tuple[list[CashExpenseResult], int, dict[str, int]]:
    """Lists cash expenses for a given shift_date and returns (items, total_santim, category_breakdown_santim)."""
    set_tenant(session, tenant_id)
    target_iso = shift_date.isoformat()

    events = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "expense.recorded",
        ).order_by(Event.created_at.desc())
    ).scalars().all()

    items: list[CashExpenseResult] = []
    total_santim = 0
    breakdown: dict[str, int] = {}

    for ev in events:
        if ev.payload.get("shift_date") != target_iso:
            continue
        amt = int(ev.payload["amount_santim"])
        cat = str(ev.payload.get("category") or "other")
        total_santim += amt
        breakdown[cat] = breakdown.get(cat, 0) + amt
        items.append(
            CashExpenseResult(
                expense_id=uuid.UUID(ev.payload["expense_id"]),
                tenant_id=tenant_id,
                shift_date=shift_date,
                amount_santim=amt,
                amount_etb=santim_to_etb(amt),
                category=cat,
                note=str(ev.payload.get("note") or ""),
                reference=ev.payload.get("reference"),
                idempotency_key=str(ev.payload.get("idempotency_key") or ""),
                recorded_by=ev.actor_id or uuid.UUID(int=0),
                recorded_at=ev.created_at,
                is_idempotent_replay=False,
            )
        )

    return items, total_santim, breakdown
