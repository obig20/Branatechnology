"""
app/kernel/pos.py

Point of Sale (POS) domain service for atomic barcode checkout, split payment tenders,
and immediate inventory stock deduction.
Enforces:
  - Rule 1: Integer Santim Math (BigInteger, never float).
  - Rule 2: Evidence Ladder (L2 digital, L3 cash).
  - Rule 3 & 8: Multi-tenant RLS isolation (set_tenant).
  - Rule 4: Append-only audit logging (pos.sale_completed).
  - Idempotency: Duplicate idempotency_key returns existing checkout without re-deducting stock.
  - Inventory consistency: Atomic stock deduction via dispatch_stock.
"""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.inventory.exceptions import InsufficientStockError, ProductNotFoundError
from app.inventory.service import dispatch_stock, get_primary_warehouse, get_product, get_total_stock_on_hand, receive_stock
from app.kernel.digital_verification import (
    InvalidReceiptError,
    extract_canonical_reference,
    find_existing_digital_reference,
    flag_duplicate_digital_reference,
    parse_payment_receipt_text,
)
from app.kernel.enums import EvidenceLevel, InvoiceState, MatchState, MatchTier, PaymentState
from app.kernel.events import append_event
from app.kernel.models import Event, Invoice, InvoiceItem, PaymentLine, PaymentMatch, Product, Retailer, Warehouse
from app.kernel.money import santim_to_etb, validate_santim
from app.kernel.tenant import set_tenant


class POSValidationError(ValueError):
    """Raised when POS cart or tender math is invalid."""


class POSPermissionError(PermissionError):
    """Raised when an operation exceeds user's role permissions (e.g. excessive discount)."""


class POSCreditLimitError(PermissionError):
    """Raised when a credit sale exceeds the customer's custom credit limit for a non-manager."""


class DuplicatePOSReferenceError(ValueError):
    """Raised when a digital payment reference code was already confirmed for another sale."""


@dataclass
class POSItemInput:
    product_id: uuid.UUID
    quantity: int
    unit_price_santim: int | None = None


@dataclass
class POSTenderInput:
    payment_method: str  # 'cash', 'telebirr', 'cbe', 'boa', 'credit'
    amount_santim: int
    reference: str | None = None
    pending_verification: bool = False


@dataclass
class POSTenderSummary:
    cash_santim: int = 0
    telebirr_santim: int = 0
    cbe_santim: int = 0
    boa_santim: int = 0
    credit_santim: int = 0


@dataclass
class POSPaymentLineInfo:
    payment_line_id: uuid.UUID
    payment_method: str
    reference: str | None
    evidence_level: str
    amount_santim: int


@dataclass
class POSCheckoutResult:
    invoice_id: uuid.UUID
    invoice_number: str
    tenant_id: uuid.UUID
    subtotal_santim: int
    discount_santim: int
    total_santim: int
    tenders: POSTenderSummary
    credit_remaining_santim: int
    items_count: int
    created_at: datetime
    is_idempotent_replay: bool = False
    payment_lines: list[POSPaymentLineInfo] = field(default_factory=list)


def _get_or_create_walkin_retailer(session: Session, tenant_id: uuid.UUID) -> Retailer:
    """Finds or creates a standard 'Walk-in Retail Customer' for anonymous POS cash/digital sales."""
    ret = session.execute(
        select(Retailer).where(
            Retailer.tenant_id == tenant_id,
            Retailer.name == "Walk-in Retail Customer",
        )
    ).scalar_one_or_none()
    if ret:
        return ret
    ret = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name="Walk-in Retail Customer",
        phone=None,
        created_at=datetime.now(timezone.utc),
    )
    session.add(ret)
    session.flush()
    return ret


def execute_pos_checkout(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    user_role: str,
    idempotency_key: str,
    items: list[POSItemInput],
    tenders: list[POSTenderInput],
    retailer_id: uuid.UUID | None = None,
    discount_santim: int = 0,
    warehouse_id: uuid.UUID | None = None,
    notes: str | None = None,
    checkout_date: date | None = None,
) -> POSCheckoutResult:
    """
    Executes an atomic POS checkout:
    1. Validates items, prices, discounts, and tender sum == total.
    2. Enforces idempotency via row_key = pos_{idempotency_key}.
    3. Creates Invoice and InvoiceItems.
    4. Deducts inventory stock via dispatch_stock.
    5. Records split payment lines and matches.
    6. Emits pos.sale_completed audit event.
    """
    set_tenant(session, tenant_id)

    clean_idemp = idempotency_key.strip()
    if not clean_idemp:
        raise POSValidationError("Idempotency key is required.")

    if not items:
        raise POSValidationError("POS cart cannot be empty.")

    # 1. Idempotency Check: look for existing pos event with this idempotency key
    pos_row_key = f"pos_{clean_idemp}"
    existing_line = session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_id,
            PaymentLine.row_key.like(f"{pos_row_key}%"),
        )
    ).scalars().first()

    if existing_line and existing_line.payment_matches:
        match = existing_line.payment_matches[0]
        inv = match.invoice
        # Existing sale found - return idempotent summary
        tender_sum = POSTenderSummary()
        all_lines = session.execute(
            select(PaymentLine).where(
                PaymentLine.tenant_id == tenant_id,
                PaymentLine.row_key.like(f"{pos_row_key}%"),
            )
        ).scalars().all()
        replay_payment_lines: list[POSPaymentLineInfo] = []
        for line in all_lines:
            rk = line.row_key or ""
            if "cash" in rk:
                tender_sum.cash_santim += line.amount_santim
                m_lbl = "cash"
            elif "telebirr" in rk:
                tender_sum.telebirr_santim += line.amount_santim
                m_lbl = "telebirr"
            elif "boa" in rk or "abyssinia" in rk:
                tender_sum.boa_santim += line.amount_santim
                m_lbl = "boa"
            elif "cbe" in rk:
                tender_sum.cbe_santim += line.amount_santim
                m_lbl = "cbe"
            else:
                m_lbl = "cash"
            replay_payment_lines.append(
                POSPaymentLineInfo(
                    payment_line_id=line.id,
                    payment_method=m_lbl,
                    reference=line.raw_reference,
                    evidence_level=line.evidence_level,
                    amount_santim=line.amount_santim,
                )
            )

        rem = inv.amount_santim - (
            tender_sum.cash_santim + tender_sum.telebirr_santim + tender_sum.cbe_santim + tender_sum.boa_santim
        )
        tender_sum.credit_santim = max(0, rem)

        return POSCheckoutResult(
            invoice_id=inv.id,
            invoice_number=inv.invoice_number,
            tenant_id=tenant_id,
            subtotal_santim=inv.amount_santim + discount_santim,
            discount_santim=discount_santim,
            total_santim=inv.amount_santim,
            tenders=tender_sum,
            credit_remaining_santim=max(0, rem),
            items_count=len(inv.items) if inv.items else len(items),
            created_at=inv.created_at,
            is_idempotent_replay=True,
            payment_lines=replay_payment_lines,
        )

    # 2. Resolve warehouse
    if not warehouse_id:
        primary_wh = get_primary_warehouse(session, tenant_id)
        if not primary_wh:
            # Fallback to any active warehouse
            primary_wh = session.execute(
                select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True))
            ).scalars().first()
            if not primary_wh:
                raise POSValidationError("No active warehouse found for inventory stock dispatch.")
        warehouse_id = primary_wh.id

    # 3. Calculate Cart Subtotal & Validate Items
    cart_subtotal_santim = 0
    resolved_items = []
    for it in items:
        if it.quantity <= 0:
            raise POSValidationError(f"Item quantity must be > 0. Got {it.quantity}.")
        prod = get_product(session, tenant_id, it.product_id)
        if not prod:
            raise ProductNotFoundError(f"Product {it.product_id} not found.")
        unit_price = it.unit_price_santim if it.unit_price_santim is not None else prod.selling_price_santim
        validate_santim(unit_price, allow_zero=False)
        line_subtotal = it.quantity * unit_price
        cart_subtotal_santim += line_subtotal
        resolved_items.append((prod, it.quantity, unit_price, line_subtotal))

    # Validate Discount
    if discount_santim < 0:
        raise POSValidationError("Discount cannot be negative.")
    if discount_santim > cart_subtotal_santim:
        raise POSValidationError("Discount cannot exceed cart subtotal.")

    # RBAC: Discount > 10% requires manager or owner (pure integer math, Rule 1)
    if discount_santim * 10 > cart_subtotal_santim:
        if user_role.lower() not in ("manager", "owner", "admin"):
            raise POSPermissionError("Manual discount exceeding 10% requires Manager or Owner privilege.")

    cart_total_santim = cart_subtotal_santim - discount_santim

    # 4. Validate Split Tenders
    tender_summary = POSTenderSummary()
    total_tender_santim = 0
    for t in tenders:
        m = t.payment_method.strip().lower()
        amt = validate_santim(t.amount_santim, allow_zero=False)
        total_tender_santim += amt
        if m == "cash":
            tender_summary.cash_santim += amt
        elif m in ("telebirr", "tb"):
            tender_summary.telebirr_santim += amt
        elif m in ("cbe", "cbe_birr", "cbebirr"):
            tender_summary.cbe_santim += amt
        elif m in ("boa", "abyssinia", "bank_of_abyssinia"):
            tender_summary.boa_santim += amt
        elif m == "credit":
            tender_summary.credit_santim += amt
        else:
            raise POSValidationError(f"Unsupported payment tender method: '{t.payment_method}'.")

    if total_tender_santim != cart_total_santim:
        raise POSValidationError(
            f"Split tenders sum ({total_tender_santim} santim) must equal cart total ({cart_total_santim} santim)."
        )

    # 5. Customer Resolution & Custom Credit Limit Enforcement
    if tender_summary.credit_santim > 0:
        if not retailer_id:
            raise POSValidationError("A customer account (retailer_id) is required when charging to a credit tab.")
        retailer = session.execute(
            select(Retailer).where(Retailer.id == retailer_id, Retailer.tenant_id == tenant_id)
        ).scalar_one_or_none()
        if not retailer:
            raise POSValidationError(f"Customer {retailer_id} not found.")

        if retailer.credit_limit_santim is not None and user_role.lower() not in ("owner", "manager", "admin"):
            open_states = (InvoiceState.OPEN.value, InvoiceState.PARTIALLY_PAID.value, InvoiceState.DISPUTED.value)
            open_invs = session.execute(
                select(Invoice).where(
                    Invoice.tenant_id == tenant_id,
                    Invoice.retailer_id == retailer.id,
                    Invoice.state.in_(open_states),
                )
            ).scalars().all()
            current_owed_santim = 0
            if open_invs:
                inv_ids = [i.id for i in open_invs]
                paid_rows = session.execute(
                    select(PaymentMatch.invoice_id, func.coalesce(func.sum(PaymentMatch.matched_santim), 0))
                    .where(
                        PaymentMatch.tenant_id == tenant_id,
                        PaymentMatch.invoice_id.in_(inv_ids),
                        PaymentMatch.state == MatchState.CONFIRMED.value,
                    )
                    .group_by(PaymentMatch.invoice_id)
                ).all()
                paid_map = {row[0]: int(row[1]) for row in paid_rows}
                for inv in open_invs:
                    current_owed_santim += max(0, inv.amount_santim - paid_map.get(inv.id, 0))

            if current_owed_santim + tender_summary.credit_santim > retailer.credit_limit_santim:
                avail_etb = santim_to_etb(max(0, retailer.credit_limit_santim - current_owed_santim))
                limit_etb = santim_to_etb(retailer.credit_limit_santim)
                req_etb = santim_to_etb(tender_summary.credit_santim)
                raise POSCreditLimitError(
                    f"Credit limit exceeded for {retailer.name}: Limit {limit_etb:,.2f} ETB, "
                    f"Available {avail_etb:,.2f} ETB, Requested {req_etb:,.2f} ETB. "
                    f"Ask an Owner/Manager to override or raise the limit."
                )
    else:
        if retailer_id:
            retailer = session.execute(
                select(Retailer).where(Retailer.id == retailer_id, Retailer.tenant_id == tenant_id)
            ).scalar_one_or_none()
            if not retailer:
                retailer = _get_or_create_walkin_retailer(session, tenant_id)
        else:
            retailer = _get_or_create_walkin_retailer(session, tenant_id)

    now_utc = datetime.now(timezone.utc)
    today_date = checkout_date or now_utc.date()

    # 6. Allocate Unique Invoice Number
    inv_num = f"INV-POS-{today_date:%y%m%d}-{secrets.token_hex(3).upper()}"
    inv_state = (
        InvoiceState.SETTLED.value
        if tender_summary.credit_santim == 0
        else (InvoiceState.OPEN.value if total_tender_santim == tender_summary.credit_santim else InvoiceState.PARTIALLY_PAID.value)
    )

    invoice = Invoice(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        invoice_number=inv_num,
        retailer_id=retailer.id,
        amount_santim=cart_total_santim,
        issued_date=today_date,
        due_date=today_date if tender_summary.credit_santim == 0 else today_date + timedelta(days=7),
        state=inv_state,
        created_at=now_utc,
        created_by=user_id,
    )
    session.add(invoice)
    session.flush()

    # 7. Create Invoice Items and Atomically Dispatch Inventory Stock
    for prod, qty, unit_price, line_subtotal in resolved_items:
        gross_profit = line_subtotal - (qty * prod.cost_price_santim)
        item_row = InvoiceItem(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            invoice_id=invoice.id,
            product_id=prod.id,
            quantity=qty,
            uom=prod.base_uom,
            unit_price_santim=unit_price,
            unit_cost_santim=prod.cost_price_santim,
            subtotal_santim=line_subtotal,
            gross_profit_santim=gross_profit,
        )
        session.add(item_row)

        # Atomic stock dispatch
        dispatch_stock(
            session,
            tenant_id=tenant_id,
            product_id=prod.id,
            warehouse_id=warehouse_id,
            quantity=qty,
            invoice_id=invoice.id,
            actor_id=user_id,
            reason=f"POS Sale {inv_num}",
        )

    # 8. Record Immediate Payment Lines & Matches for Non-Credit Tenders
    seen_digital_refs: set[str] = set()
    created_payment_lines: list[POSPaymentLineInfo] = []
    for t in tenders:
        m = t.payment_method.strip().lower()
        if m == "credit" or t.amount_santim <= 0:
            continue

        is_digital = m in ("telebirr", "tb", "cbe", "cbe_birr", "cbebirr", "boa", "abyssinia", "bank_of_abyssinia")
        if m in ("telebirr", "tb"):
            norm_method = "telebirr"
        elif m in ("boa", "abyssinia", "bank_of_abyssinia"):
            norm_method = "boa"
        elif m in ("cbe", "cbe_birr", "cbebirr"):
            norm_method = "cbe"
        else:
            norm_method = "cash"

        clean_ref: str | None = None
        if t.reference and t.reference.strip():
            if is_digital:
                try:
                    clean_ref, _detected_prov, _ = extract_canonical_reference(
                        t.reference, fallback_provider=norm_method
                    )
                except InvalidReceiptError as exc:
                    raise POSValidationError(str(exc)) from exc
            else:
                clean_ref = t.reference.strip().upper()

        if is_digital and clean_ref:
            if clean_ref in seen_digital_refs:
                raise DuplicatePOSReferenceError(
                    f"Digital transaction reference '{clean_ref}' cannot be used twice in the same checkout."
                )
            existing_ref = find_existing_digital_reference(session, tenant_id=tenant_id, reference=clean_ref)
            if existing_ref:
                msg = flag_duplicate_digital_reference(
                    session,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    reference=clean_ref,
                    existing_line=existing_ref,
                    source="pos_checkout",
                )
                raise DuplicatePOSReferenceError(msg)
            seen_digital_refs.add(clean_ref)

        evidence = (
            EvidenceLevel.L4.value
            if (is_digital and (not clean_ref or t.pending_verification))
            else (
                EvidenceLevel.L2.value
                if is_digital
                else EvidenceLevel.L3.value
            )
        )
        t_row_key = f"{pos_row_key}_{norm_method}_{secrets.token_hex(2)}"

        payment_line = PaymentLine(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            source_ref=f"POS-{norm_method.upper()}-{clean_ref or clean_idemp[:6]}",
            row_key=t_row_key,
            amount_santim=t.amount_santim,
            value_date=today_date,
            counterparty_name=retailer.name,
            raw_reference=clean_ref or f"POS checkout tender via {norm_method}",
            evidence_level=evidence,
            state=PaymentState.CONFIRMED.value,
            is_previously_reversed=False,
            created_at=now_utc,
        )
        session.add(payment_line)
        session.flush()
        created_payment_lines.append(
            POSPaymentLineInfo(
                payment_line_id=payment_line.id,
                payment_method=norm_method,
                reference=clean_ref,
                evidence_level=evidence,
                amount_santim=t.amount_santim,
            )
        )

        if evidence == EvidenceLevel.L2.value and clean_ref:
            append_event(
                session,
                tenant_id=tenant_id,
                event_type="payment.verified",
                aggregate_type="payment_line",
                aggregate_id=payment_line.id,
                actor_id=user_id,
                payload={
                    "payment_line_id": str(payment_line.id),
                    "provider": norm_method,
                    "reference": clean_ref,
                    "amount_santim": t.amount_santim,
                    "amount_etb": santim_to_etb(t.amount_santim),
                    "evidence_level": EvidenceLevel.L2.value,
                    "invoice_id": str(invoice.id),
                },
            )

        match = PaymentMatch(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            payment_line_id=payment_line.id,
            invoice_id=invoice.id,
            matched_santim=t.amount_santim,
            tier=MatchTier.TIER_A.value,
            state=MatchState.CONFIRMED.value,
            confirmed_by=user_id,
            confirmed_at=now_utc,
            created_at=now_utc,
        )
        session.add(match)

    # 9. Append-Only Audit Event
    append_event(
        session,
        tenant_id=tenant_id,
        event_type="pos.sale_completed",
        aggregate_type="invoice",
        aggregate_id=invoice.id,
        actor_id=user_id,
        payload={
            "invoice_number": inv_num,
            "idempotency_key": clean_idemp,
            "retailer_id": str(retailer.id),
            "cart_subtotal_santim": cart_subtotal_santim,
            "discount_santim": discount_santim,
            "cart_total_santim": cart_total_santim,
            "items_count": len(resolved_items),
            "tender_summary": {
                "cash_santim": tender_summary.cash_santim,
                "telebirr_santim": tender_summary.telebirr_santim,
                "cbe_santim": tender_summary.cbe_santim,
                "boa_santim": tender_summary.boa_santim,
                "credit_santim": tender_summary.credit_santim,
            },
            "warehouse_id": str(warehouse_id),
            "notes": notes,
        },
    )

    return POSCheckoutResult(
        invoice_id=invoice.id,
        invoice_number=inv_num,
        tenant_id=tenant_id,
        subtotal_santim=cart_subtotal_santim,
        discount_santim=discount_santim,
        total_santim=cart_total_santim,
        tenders=tender_summary,
        credit_remaining_santim=tender_summary.credit_santim,
        items_count=len(resolved_items),
        created_at=now_utc,
        is_idempotent_replay=False,
        payment_lines=created_payment_lines,
    )


@dataclass(frozen=True)
class SMSSaleSuggestion:
    product_id: uuid.UUID
    sku: str
    name: str
    quantity: int
    unit_price_santim: int
    total_santim: int
    on_hand: int


@dataclass(frozen=True)
class SMSSalePreviewResult:
    amount_santim: int
    method: str
    reference_code: str
    payer_name: str | None
    timestamp: str
    already_recorded: bool
    already_recorded_at: str | None
    suggestions: list[SMSSaleSuggestion]


def preview_sms_sale(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    sms_text: str,
) -> SMSSalePreviewResult:
    """
    Read-only helper: parses a Telebirr/CBE SMS, checks if reference_code was already
    recorded, and returns exact-match single-SKU product suggestions where
    quantity * selling_price_santim == amount_santim.
    """
    set_tenant(session, tenant_id)
    parsed = parse_payment_receipt_text(sms_text)
    if parsed.amount_santim <= 0:
        raise POSValidationError("Could not extract a valid ETB amount from SMS text.")

    if parsed.provider == "cbe":
        method = "cbe_birr"
    elif parsed.provider == "boa":
        method = "boa"
    else:
        method = "telebirr"

    existing_ref = find_existing_digital_reference(session, tenant_id=tenant_id, reference=parsed.reference)

    products = session.execute(
        select(Product).where(
            Product.tenant_id == tenant_id,
            Product.is_active == True,  # noqa: E712
        )
    ).scalars().all()

    suggestions: list[SMSSaleSuggestion] = []
    for p in products:
        if p.selling_price_santim > 0 and parsed.amount_santim % p.selling_price_santim == 0:
            qty = parsed.amount_santim // p.selling_price_santim
            if qty >= 1:
                on_hand = get_total_stock_on_hand(session, tenant_id, p.id)
                suggestions.append(
                    SMSSaleSuggestion(
                        product_id=p.id,
                        sku=p.sku,
                        name=p.name,
                        quantity=qty,
                        unit_price_santim=p.selling_price_santim,
                        total_santim=parsed.amount_santim,
                        on_hand=on_hand,
                    )
                )

    suggestions.sort(key=lambda s: (0 if s.on_hand >= s.quantity else 1, s.quantity, s.name))

    return SMSSalePreviewResult(
        amount_santim=parsed.amount_santim,
        method=method,
        reference_code=parsed.reference,
        payer_name=parsed.payer_name,
        timestamp=(parsed.value_date or datetime.now(timezone.utc).date()).isoformat(),
        already_recorded=existing_ref is not None,
        already_recorded_at=existing_ref.created_at.isoformat() if existing_ref and existing_ref.created_at else None,
        suggestions=suggestions[:8],
    )


@dataclass(frozen=True)
class POSVoidResult:
    invoice_id: uuid.UUID
    invoice_number: str
    total_santim: int
    cash_refund_santim: int
    restored_units: int
    reason: str
    voided_at: datetime
    is_idempotent_replay: bool = False


def void_pos_sale(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    user_role: str,
    invoice_id: uuid.UUID,
    reason: str,
    idempotency_key: str,
) -> POSVoidResult:
    """
    Controlled Owner/Manager POS sale void:
      - Enforces RBAC (Owner/Manager/Admin only; Cashiers 403).
      - Idempotent via idempotency_key in append-only pos.sale_voided events.
      - Restores InvoiceItem quantities to stock_levels, reverses payment matches/lines,
        marks Invoice VOID, and emits pos.sale_voided.
    """
    set_tenant(session, tenant_id)

    if user_role.lower() not in ("owner", "manager", "admin"):
        raise POSPermissionError("Only an Owner or Manager can void a POS sale.")

    clean_reason = reason.strip()
    if not clean_reason:
        raise POSValidationError("Void reason is required.")

    clean_idemp = idempotency_key.strip()
    if not clean_idemp:
        raise POSValidationError("Idempotency key is required.")

    # Idempotency check
    prior_voids = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "pos.sale_voided",
        ).order_by(Event.created_at.desc())
    ).scalars().all()
    for ev in prior_voids:
        if ev.payload.get("idempotency_key") == clean_idemp:
            return POSVoidResult(
                invoice_id=uuid.UUID(ev.payload["invoice_id"]),
                invoice_number=str(ev.payload["invoice_number"]),
                total_santim=int(ev.payload["total_santim"]),
                cash_refund_santim=int(ev.payload.get("cash_refund_santim", 0)),
                restored_units=int(ev.payload.get("restored_units", 0)),
                reason=str(ev.payload.get("reason") or clean_reason),
                voided_at=ev.created_at,
                is_idempotent_replay=True,
            )

    invoice = session.execute(
        select(Invoice).where(Invoice.id == invoice_id, Invoice.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if not invoice:
        raise POSValidationError("POS invoice not found.")
    if invoice.state == InvoiceState.VOID.value:
        raise POSValidationError(f"Invoice '{invoice.invoice_number}' is already voided.")

    wh = get_primary_warehouse(session, tenant_id)
    if not wh:
        raise POSValidationError("No warehouse found to restore voided stock.")

    restored_units = 0
    for item in invoice.items:
        if item.product_id and item.quantity > 0:
            receive_stock(
                session,
                tenant_id=tenant_id,
                product_id=item.product_id,
                warehouse_id=wh.id,
                quantity=item.quantity,
                unit_cost_santim=item.unit_cost_santim,
                actor_id=user_id,
                reference_id=str(invoice.id),
                reason=f"Void POS Sale {invoice.invoice_number}: {clean_reason}",
            )
            restored_units += item.quantity

    # Reverse immediate payment matches & lines
    cash_refund_santim = 0
    matches = session.execute(
        select(PaymentMatch).where(
            PaymentMatch.tenant_id == tenant_id,
            PaymentMatch.invoice_id == invoice.id,
            PaymentMatch.state == MatchState.CONFIRMED.value,
        )
    ).scalars().all()
    for m in matches:
        m.state = MatchState.REVERSED.value
        pl = m.payment_line
        if pl:
            if "CASH" in (pl.source_ref or "").upper():
                cash_refund_santim += m.matched_santim
            if not (pl.source_ref or "").upper().startswith("REPAY-"):
                pl.state = PaymentState.REJECTED.value

    invoice.state = InvoiceState.VOID.value
    now_utc = datetime.now(timezone.utc)

    append_event(
        session,
        tenant_id=tenant_id,
        event_type="pos.sale_voided",
        aggregate_type="invoice",
        aggregate_id=invoice.id,
        actor_id=user_id,
        payload={
            "invoice_id": str(invoice.id),
            "invoice_number": invoice.invoice_number,
            "issued_date": invoice.issued_date.isoformat(),
            "void_date": now_utc.date().isoformat(),
            "total_santim": invoice.amount_santim,
            "cash_refund_santim": cash_refund_santim,
            "restored_units": restored_units,
            "reason": clean_reason,
            "idempotency_key": clean_idemp,
        },
    )

    return POSVoidResult(
        invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        total_santim=invoice.amount_santim,
        cash_refund_santim=cash_refund_santim,
        restored_units=restored_units,
        reason=clean_reason,
        voided_at=now_utc,
        is_idempotent_replay=False,
    )
