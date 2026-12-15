"""
app/kernel/receipts.py

Canonical Bilingual (Amharic & English) Receipt Service for POS Sales and
Customer Credit Repayments.

Enforces:
  - Rule 1: Integer Santim Math (BigInteger / integer divmod formatting; never float).
  - Rule 2: Evidence Ladder status labels surfaced on digital tenders (L2 vs L4 vs L3).
  - Rule 3 & 8: Forced PostgreSQL Multi-Tenant RLS (set_tenant).
  - Rule 4: Append-only receipt.shared audit events with client idempotency_key deduplication.
  - Timezone: Africa/Addis_Ababa (EAT, UTC+03:00).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kernel.enums import InvoiceState, MatchState
from app.kernel.events import append_event
from app.kernel.models import (
    Event,
    Invoice,
    InvoiceItem,
    PaymentLine,
    PaymentMatch,
    Product,
    Retailer,
    Tenant,
    User,
)
from app.kernel.tenant import set_tenant

try:
    EAT_TZ = ZoneInfo("Africa/Addis_Ababa")
except Exception:
    EAT_TZ = timezone(timedelta(hours=3), name="EAT")

VALID_SHARE_CHANNELS = frozenset({"whatsapp", "bluetooth_thermal", "copy"})
VALID_RECEIPT_TYPES = frozenset({"pos", "repayment"})
VALID_RECEIPT_LANGUAGES = frozenset({"en", "am", "bilingual"})

ESCPOS_MAX_COLS = 32

NON_FISCAL_DISCLAIMER_EN = "Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt"
NON_FISCAL_DISCLAIMER_AM = "የውስጥ የሽያጭ መመዝገቢያ — የግብር (MOR) ደረሰኝ አይደለም"
NON_FISCAL_ESCPOS_LINES = (
    "Internal Commercial Slip -",
    "Not an Official MOR Fiscal",
    "Tax Receipt",
)


class ReceiptNotFoundError(ValueError):
    """Raised when a receipt target does not exist for the current tenant."""


class InvalidReceiptShareError(ValueError):
    """Raised when receipt share logging parameters are invalid."""


@dataclass
class POSReceiptLineItem:
    product_id: uuid.UUID
    sku: str
    name: str
    quantity: int
    uom: str
    unit_price_santim: int
    subtotal_santim: int


@dataclass
class POSReceiptTenderItem:
    method: str
    label_en: str
    label_am: str
    amount_santim: int
    reference: str | None
    evidence_level: str | None
    status_label_en: str
    status_label_am: str


@dataclass
class POSReceiptData:
    invoice_id: uuid.UUID
    receipt_number: str
    date_time_iso: str
    date_time_eat_formatted: str
    shop_name: str
    shop_phone: str | None
    shop_tin: str | None
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str | None
    items: list[POSReceiptLineItem]
    subtotal_santim: int
    discount_santim: int
    total_santim: int
    tenders: list[POSReceiptTenderItem]
    credit_added_santim: int
    invoice_remaining_santim: int
    customer_open_balance_santim: int
    text_bilingual: str
    text_am: str
    text_en: str
    escpos_lines: list[str]


@dataclass
class RepaymentReceiptAllocation:
    invoice_id: uuid.UUID
    invoice_number: str
    allocated_santim: int
    remaining_santim: int
    state: str


@dataclass
class RepaymentReceiptData:
    repayment_id: uuid.UUID
    receipt_number: str
    date_time_iso: str
    date_time_eat_formatted: str
    shop_name: str
    shop_phone: str | None
    shop_tin: str | None
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str | None
    previous_balance_santim: int
    amount_paid_santim: int
    remaining_balance_santim: int
    payment_method: str
    reference: str | None
    evidence_level: str
    notes: str | None
    allocations: list[RepaymentReceiptAllocation]
    text_bilingual: str
    text_am: str
    text_en: str
    escpos_lines: list[str]


@dataclass
class ReceiptShareLogResult:
    event_id: uuid.UUID
    receipt_type: str
    resource_id: uuid.UUID
    channel: str
    language: str
    is_idempotent_replay: bool
    logged_at: datetime


# ---------------------------------------------------------------------------
# Formatting Helpers (Pure integer santim math, Africa/Addis_Ababa, 32-col)
# ---------------------------------------------------------------------------
def format_etb_santim(santim: int) -> str:
    """Format integer santim deterministically as comma-grouped ETB with 2 decimals."""
    val = int(santim)
    sign = "-" if val < 0 else ""
    birr, cents = divmod(abs(val), 100)
    return f"{sign}{birr:,}.{cents:02d}"


def format_eat_datetime(dt: datetime | None) -> tuple[str, str]:
    """Convert a UTC/aware datetime to Africa/Addis_Ababa ISO & human EAT string."""
    base = dt or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    eat_dt = base.astimezone(EAT_TZ)
    return eat_dt.isoformat(), eat_dt.strftime("%Y-%m-%d %H:%M EAT")


def _sanitize_ascii(text: str, fallback: str = "") -> str:
    cleaned = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in (text or ""))
    collapsed = re.sub(r"\s+", " ", cleaned).strip()
    return collapsed or fallback


def _fmt_pair_32(left: str, right: str) -> list[str]:
    """Format a left/right pair into <= 32-column ESC/POS lines."""
    l_ascii = _sanitize_ascii(left, "Item")
    r_ascii = _sanitize_ascii(right)
    if len(l_ascii) + 1 + len(r_ascii) <= ESCPOS_MAX_COLS:
        spaces = ESCPOS_MAX_COLS - len(l_ascii) - len(r_ascii)
        return [f"{l_ascii}{' ' * spaces}{r_ascii}"]
    lines = [l_ascii[i : i + ESCPOS_MAX_COLS] for i in range(0, len(l_ascii), ESCPOS_MAX_COLS)]
    if r_ascii:
        lines.append(r_ascii.rjust(ESCPOS_MAX_COLS)[:ESCPOS_MAX_COLS])
    return lines


def _center_32(text: str) -> str:
    clean = _sanitize_ascii(text, "Daily Close")[:ESCPOS_MAX_COLS]
    return clean.center(ESCPOS_MAX_COLS)[:ESCPOS_MAX_COLS]


def _load_shop_metadata(session: Session, tenant_id: uuid.UUID) -> tuple[str, str | None, str | None]:
    tenant = session.execute(select(Tenant).where(Tenant.id == tenant_id)).scalar_one_or_none()
    if not tenant:
        raise ReceiptNotFoundError(f"Tenant {tenant_id} not found.")

    owner = session.execute(
        select(User)
        .where(
            User.tenant_id == tenant_id,
            User.role == "owner",
            User.is_active.is_(True),
        )
        .order_by(User.created_at.asc())
    ).scalars().first()
    shop_phone = owner.phone if owner and owner.phone else None
    shop_tin = getattr(tenant, "tin_number", None)
    return tenant.name, shop_phone, shop_tin


def _compute_customer_open_balance_santim(
    session: Session,
    tenant_id: uuid.UUID,
    retailer_id: uuid.UUID,
) -> int:
    open_invoices = session.execute(
        select(Invoice).where(
            Invoice.tenant_id == tenant_id,
            Invoice.retailer_id == retailer_id,
            Invoice.state.in_([InvoiceState.OPEN.value, InvoiceState.PARTIALLY_PAID.value]),
        )
    ).scalars().all()
    if not open_invoices:
        return 0

    inv_ids = [inv.id for inv in open_invoices]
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

    total = 0
    for inv in open_invoices:
        rem = inv.amount_santim - paid_map.get(inv.id, 0)
        if rem > 0:
            total += rem
    return total


def _tender_labels(method: str, evidence_level: str | None) -> tuple[str, str, str, str, str]:
    m = method.strip().lower()
    if m in ("telebirr", "tb"):
        norm = "telebirr"
        lbl_en, lbl_am = "Telebirr", "ቴሌብር"
    elif m in ("cbe", "cbe_birr", "cbebirr"):
        norm = "cbe"
        lbl_en, lbl_am = "CBE Birr", "ሲቢኢ ብር"
    elif m in ("boa", "abyssinia", "bank_of_abyssinia"):
        norm = "boa"
        lbl_en, lbl_am = "Bank of Abyssinia", "አቢሲኒያ ባንክ"
    elif m == "credit":
        norm = "credit"
        lbl_en, lbl_am = "Credit Added", "ብድር ተጨምሯል"
        return norm, lbl_en, lbl_am, "Credit Tab", "በብድር"
    elif m == "cash":
        norm = "cash"
        lbl_en, lbl_am = "Cash", "ጥሬ ገንዘብ"
    else:
        norm = m
        lbl_en, lbl_am = m.title(), m.title()

    ev = (evidence_level or "").upper()
    if ev == "L4":
        return norm, lbl_en, lbl_am, "L4 Unverified", "L4 ያልተረጋገጠ"
    if ev in ("L1", "L2"):
        return norm, lbl_en, lbl_am, f"{ev} Verified", f"{ev} የተረጋገጠ"
    if ev == "L3":
        return norm, lbl_en, lbl_am, f"L3 {lbl_en}", f"L3 {lbl_am}"
    return norm, lbl_en, lbl_am, lbl_en, lbl_am


def _extract_method_and_ref(line: PaymentLine) -> tuple[str, str | None]:
    rk = (line.row_key or "").lower()
    sr = (line.source_ref or "").lower()

    method = "cash"
    for candidate, norm in (
        ("cbe_birr", "cbe"),
        ("cbebirr", "cbe"),
        ("bank_of_abyssinia", "boa"),
        ("abyssinia", "boa"),
        ("telebirr", "telebirr"),
        ("cbe", "cbe"),
        ("boa", "boa"),
        ("cash", "cash"),
        ("tb", "telebirr"),
    ):
        if f"_{candidate}_" in rk or rk.endswith(f"_{candidate}") or f"-{candidate}-" in sr or sr.startswith(f"{candidate}-"):
            method = norm
            break

    raw_ref = (line.raw_reference or "").strip()
    if raw_ref and not raw_ref.lower().startswith("pos checkout tender via ") and not raw_ref.lower().startswith("customer repayment via "):
        ref = raw_ref
    elif line.source_ref and (
        line.source_ref.upper().startswith("TELEBIRR-")
        or line.source_ref.upper().startswith("CBE-")
        or line.source_ref.upper().startswith("BOA-")
    ):
        ref = line.source_ref.split("-", 1)[1].strip() or None
    else:
        ref = None
    return method, ref


def _build_pos_texts_and_escpos(
    *,
    receipt_number: str,
    eat_formatted: str,
    shop_name: str,
    shop_phone: str | None,
    shop_tin: str | None,
    customer_name: str,
    items: list[POSReceiptLineItem],
    subtotal_santim: int,
    discount_santim: int,
    total_santim: int,
    tenders: list[POSReceiptTenderItem],
    customer_open_balance_santim: int,
) -> tuple[str, str, str, list[str]]:
    meta_en = []
    meta_am = []
    meta_bi = []
    if shop_tin:
        meta_en.append(f"TIN: {shop_tin}")
        meta_am.append(f"TIN: {shop_tin}")
        meta_bi.append(f"TIN: {shop_tin}")
    if shop_phone:
        meta_en.append(f"Tel: {shop_phone}")
        meta_am.append(f"ስልክ: {shop_phone}")
        meta_bi.append(f"ስልክ / Tel: {shop_phone}")

    # Bilingual lines
    bi_lines = [
        f"🧾 {shop_name}",
        *meta_bi,
        "━━━━━━━━━━━━━━━━━━━━",
        f"ደረሰኝ / Receipt: {receipt_number}",
        f"ቀን / Date: {eat_formatted}",
        f"ደንበኛ / Customer: {customer_name}",
        "────────────────────",
        "እቃዎች / Items:",
    ]
    en_lines = [
        shop_name,
        *meta_en,
        "--------------------",
        f"Receipt: {receipt_number}",
        f"Date: {eat_formatted}",
        f"Customer: {customer_name}",
        "--------------------",
        "Items:",
    ]
    am_lines = [
        f"🧾 {shop_name}",
        *meta_am,
        "━━━━━━━━━━━━━━━━━━━━",
        f"የደረሰኝ ቁጥር: {receipt_number}",
        f"ቀን እና ሰዓት: {eat_formatted}",
        f"ደንበኛ: {customer_name}",
        "────────────────────",
        "የተሸጡ እቃዎች:",
    ]

    escpos: list[str] = [
        _center_32(shop_name),
        *([_center_32(f"TIN: {shop_tin}")] if shop_tin else []),
        *([_center_32(f"Tel: {shop_phone}")] if shop_phone else []),
        "-" * ESCPOS_MAX_COLS,
        *_fmt_pair_32("Receipt:", receipt_number),
        *_fmt_pair_32("Date:", eat_formatted),
        *_fmt_pair_32("Cust:", _sanitize_ascii(customer_name, "Customer")),
        "-" * ESCPOS_MAX_COLS,
    ]

    for item in items:
        u_str = format_etb_santim(item.unit_price_santim)
        s_str = format_etb_santim(item.subtotal_santim)
        bi_lines.append(f"• {item.name}\n  {item.quantity} {item.uom} x {u_str} = {s_str} ETB")
        en_lines.append(f"- {item.name}: {item.quantity} {item.uom} x {u_str} = {s_str} ETB")
        am_lines.append(f"• {item.name}\n  {item.quantity} {item.uom} x {u_str} = {s_str} ብር")
        esc_name = _sanitize_ascii(item.name, item.sku)[:ESCPOS_MAX_COLS]
        escpos.append(esc_name)
        escpos.extend(_fmt_pair_32(f"  {item.quantity}x{u_str}", s_str))

    bi_lines.append("────────────────────")
    en_lines.append("--------------------")
    am_lines.append("────────────────────")
    escpos.append("-" * ESCPOS_MAX_COLS)

    if discount_santim > 0:
        sub_str = format_etb_santim(subtotal_santim)
        disc_str = format_etb_santim(discount_santim)
        bi_lines.append(f"ንዑስ ድምር / Subtotal: {sub_str} ETB")
        bi_lines.append(f"ቅናሽ / Discount: -{disc_str} ETB")
        en_lines.append(f"Subtotal: {sub_str} ETB")
        en_lines.append(f"Discount: -{disc_str} ETB")
        am_lines.append(f"ንዑስ ድምር: {sub_str} ብር")
        am_lines.append(f"ቅናሽ: -{disc_str} ብር")
        escpos.extend(_fmt_pair_32("Subtotal", f"{sub_str} ETB"))
        escpos.extend(_fmt_pair_32("Discount", f"-{disc_str} ETB"))

    tot_str = format_etb_santim(total_santim)
    bi_lines.append(f"ጠቅላላ / Total: {tot_str} ETB")
    en_lines.append(f"Total: {tot_str} ETB")
    am_lines.append(f"ጠቅላላ ድምር: {tot_str} ብር")
    escpos.extend(_fmt_pair_32("TOTAL", f"{tot_str} ETB"))

    bi_lines.append("────────────────────")
    bi_lines.append("የክፍያ ዝርዝር / Payments:")
    en_lines.append("--------------------")
    en_lines.append("Payments:")
    am_lines.append("────────────────────")
    am_lines.append("የክፍያ ዝርዝር:")
    escpos.append("-" * ESCPOS_MAX_COLS)

    for td in tenders:
        amt_str = format_etb_santim(td.amount_santim)
        ref_part_en = f", Ref {td.reference}" if td.reference else ""
        ref_part_am = f"፣ ቁጥር {td.reference}" if td.reference else ""
        bi_lines.append(f"• {td.label_am} / {td.label_en} ({td.status_label_en}{ref_part_en}): {amt_str} ETB")
        en_lines.append(f"- {td.label_en} ({td.status_label_en}{ref_part_en}): {amt_str} ETB")
        am_lines.append(f"• {td.label_am} ({td.status_label_am}{ref_part_am}): {amt_str} ብር")
        esc_lbl = td.label_en
        if td.evidence_level:
            esc_lbl = f"{esc_lbl} ({td.evidence_level})"
        escpos.extend(_fmt_pair_32(esc_lbl, amt_str))
        if td.reference:
            escpos.extend(_fmt_pair_32("  Ref:", _sanitize_ascii(td.reference)))

    bal_str = format_etb_santim(customer_open_balance_santim)
    bi_lines.extend(
        [
            "────────────────────",
            f"ቀሪ ጠቅላላ ብድር / Open Credit Balance: {bal_str} ETB",
            "━━━━━━━━━━━━━━━━━━━━",
            "እናመሰግናለን! / Thank you!",
            "Powered by Daily Close",
            NON_FISCAL_DISCLAIMER_AM,
            NON_FISCAL_DISCLAIMER_EN,
        ]
    )
    en_lines.extend(
        [
            "--------------------",
            f"Open Credit Balance: {bal_str} ETB",
            "--------------------",
            "Thank you for your business!",
            "Powered by Daily Close",
            NON_FISCAL_DISCLAIMER_EN,
        ]
    )
    am_lines.extend(
        [
            "────────────────────",
            f"ቀሪ ጠቅላላ የብድር ዕዳ: {bal_str} ብር",
            "━━━━━━━━━━━━━━━━━━━━",
            "ስለግብይቱ እናመሰግናለን!",
            "Powered by Daily Close",
            NON_FISCAL_DISCLAIMER_AM,
        ]
    )
    escpos.extend(
        [
            "-" * ESCPOS_MAX_COLS,
            *_fmt_pair_32("Open Credit Bal:", f"{bal_str} ETB"),
            "-" * ESCPOS_MAX_COLS,
            _center_32("Thank you!"),
            _center_32("Powered by Daily Close"),
            *(_center_32(line) for line in NON_FISCAL_ESCPOS_LINES),
        ]
    )

    return "\n".join(bi_lines), "\n".join(am_lines), "\n".join(en_lines), escpos


def _build_repayment_texts_and_escpos(
    *,
    receipt_number: str,
    eat_formatted: str,
    shop_name: str,
    shop_phone: str | None,
    shop_tin: str | None,
    customer_name: str,
    previous_balance_santim: int,
    amount_paid_santim: int,
    remaining_balance_santim: int,
    payment_method: str,
    reference: str | None,
    evidence_level: str,
    notes: str | None,
) -> tuple[str, str, str, list[str]]:
    _, method_en, method_am, status_en, status_am = _tender_labels(payment_method, evidence_level)
    prev_str = format_etb_santim(previous_balance_santim)
    paid_str = format_etb_santim(amount_paid_santim)
    rem_str = format_etb_santim(remaining_balance_santim)

    ref_line_en = f"Ref: {reference}" if reference else ""
    ref_line_am = f"ማመሳከሪያ: {reference}" if reference else ""
    ref_line_bi = f"ማመሳከሪያ / Ref: {reference}" if reference else ""

    meta_en = ([f"TIN: {shop_tin}"] if shop_tin else []) + ([f"Tel: {shop_phone}"] if shop_phone else [])
    meta_am = ([f"TIN: {shop_tin}"] if shop_tin else []) + ([f"ስልክ: {shop_phone}"] if shop_phone else [])
    meta_bi = ([f"TIN: {shop_tin}"] if shop_tin else []) + ([f"ስልክ / Tel: {shop_phone}"] if shop_phone else [])

    bi_lines = [
        f"🧾 {shop_name}",
        *meta_bi,
        "━━━━━━━━━━━━━━━━━━━━",
        f"የብድር ክፍያ ደረሰኝ / Credit Repayment Receipt: {receipt_number}",
        f"ቀን / Date: {eat_formatted}",
        f"ደንበኛ / Customer: {customer_name}",
        "────────────────────",
        f"ቀዳሚ ዕዳ / Previous Balance: {prev_str} ETB",
        f"የተከፈለ / Amount Paid: {paid_str} ETB",
        f"ዘዴ / Method: {method_am} / {method_en} ({status_en})",
        *([ref_line_bi] if ref_line_bi else []),
        *([f"ማስታወሻ / Note: {notes}"] if notes else []),
        "────────────────────",
        f"ቀሪ ዕዳ / Remaining Balance: {rem_str} ETB",
        "━━━━━━━━━━━━━━━━━━━━",
        "እናመሰግናለን! / Thank you!",
        "Powered by Daily Close",
        NON_FISCAL_DISCLAIMER_AM,
        NON_FISCAL_DISCLAIMER_EN,
    ]
    en_lines = [
        shop_name,
        *meta_en,
        "--------------------",
        f"Credit Repayment Receipt: {receipt_number}",
        f"Date: {eat_formatted}",
        f"Customer: {customer_name}",
        "--------------------",
        f"Previous Balance: {prev_str} ETB",
        f"Amount Paid: {paid_str} ETB",
        f"Method: {method_en} ({status_en})",
        *([ref_line_en] if ref_line_en else []),
        *([f"Note: {notes}"] if notes else []),
        "--------------------",
        f"Remaining Balance: {rem_str} ETB",
        "--------------------",
        "Thank you for your payment!",
        "Powered by Daily Close",
        NON_FISCAL_DISCLAIMER_EN,
    ]
    am_lines = [
        f"🧾 {shop_name}",
        *meta_am,
        "━━━━━━━━━━━━━━━━━━━━",
        f"የብድር ክፍያ ደረሰኝ: {receipt_number}",
        f"ቀን እና ሰዓት: {eat_formatted}",
        f"ደንበኛ: {customer_name}",
        "────────────────────",
        f"ቀዳሚ ዕዳ: {prev_str} ብር",
        f"የተከፈለ መጠን: {paid_str} ብር",
        f"የክፍያ ዘዴ: {method_am} ({status_am})",
        *([ref_line_am] if ref_line_am else []),
        *([f"ማስታወሻ: {notes}"] if notes else []),
        "────────────────────",
        f"ቀሪ ዕዳ: {rem_str} ብር",
        "━━━━━━━━━━━━━━━━━━━━",
        "ስለክፍያው እናመሰግናለን!",
        "Powered by Daily Close",
        NON_FISCAL_DISCLAIMER_AM,
    ]

    escpos: list[str] = [
        _center_32(shop_name),
        *([_center_32(f"TIN: {shop_tin}")] if shop_tin else []),
        *([_center_32(f"Tel: {shop_phone}")] if shop_phone else []),
        "-" * ESCPOS_MAX_COLS,
        _center_32("CREDIT REPAYMENT RECEIPT"),
        *_fmt_pair_32("Receipt:", receipt_number),
        *_fmt_pair_32("Date:", eat_formatted),
        *_fmt_pair_32("Cust:", _sanitize_ascii(customer_name, "Customer")),
        "-" * ESCPOS_MAX_COLS,
        *_fmt_pair_32("Prev Balance:", f"{prev_str} ETB"),
        *_fmt_pair_32("Amount Paid:", f"{paid_str} ETB"),
        *_fmt_pair_32("Method:", f"{method_en} ({evidence_level})"),
        *(_fmt_pair_32("Ref:", _sanitize_ascii(reference)) if reference else []),
        "-" * ESCPOS_MAX_COLS,
        *_fmt_pair_32("Rem Balance:", f"{rem_str} ETB"),
        "-" * ESCPOS_MAX_COLS,
        _center_32("Thank you!"),
        _center_32("Powered by Daily Close"),
        *(_center_32(line) for line in NON_FISCAL_ESCPOS_LINES),
    ]

    return "\n".join(bi_lines), "\n".join(am_lines), "\n".join(en_lines), escpos


# ---------------------------------------------------------------------------
# Public Domain Functions
# ---------------------------------------------------------------------------
def build_pos_receipt(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    invoice_id: uuid.UUID,
) -> POSReceiptData:
    """Build canonical bilingual POS receipt from integer santim ledger records."""
    set_tenant(session, tenant_id)

    row = session.execute(
        select(Invoice, Retailer)
        .join(Retailer, Invoice.retailer_id == Retailer.id)
        .where(Invoice.tenant_id == tenant_id, Invoice.id == invoice_id)
    ).first()
    if not row:
        raise ReceiptNotFoundError(f"POS invoice {invoice_id} not found.")

    inv, retailer = row
    shop_name, shop_phone, shop_tin = _load_shop_metadata(session, tenant_id)
    date_time_iso, date_time_eat_formatted = format_eat_datetime(inv.created_at)

    item_rows = session.execute(
        select(InvoiceItem, Product)
        .join(Product, InvoiceItem.product_id == Product.id)
        .where(InvoiceItem.tenant_id == tenant_id, InvoiceItem.invoice_id == inv.id)
        .order_by(InvoiceItem.id.asc())
    ).all()

    items: list[POSReceiptLineItem] = []
    items_subtotal_santim = 0
    for inv_item, prod in item_rows:
        items_subtotal_santim += int(inv_item.subtotal_santim)
        items.append(
            POSReceiptLineItem(
                product_id=prod.id,
                sku=prod.sku,
                name=prod.name,
                quantity=int(inv_item.quantity),
                uom=inv_item.uom,
                unit_price_santim=int(inv_item.unit_price_santim),
                subtotal_santim=int(inv_item.subtotal_santim),
            )
        )

    pos_event = session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "pos.sale_completed",
            Event.aggregate_id == inv.id,
        )
    ).scalar_one_or_none()

    discount_santim = 0
    subtotal_santim = items_subtotal_santim if items else int(inv.amount_santim)
    if pos_event and isinstance(pos_event.payload, dict):
        ev_sub = pos_event.payload.get("cart_subtotal_santim")
        ev_disc = pos_event.payload.get("discount_santim")
        if ev_sub is not None:
            subtotal_santim = int(ev_sub)
        if ev_disc is not None:
            discount_santim = int(ev_disc)
    elif items and items_subtotal_santim > inv.amount_santim:
        discount_santim = items_subtotal_santim - int(inv.amount_santim)

    match_rows = session.execute(
        select(PaymentMatch, PaymentLine)
        .join(PaymentLine, PaymentMatch.payment_line_id == PaymentLine.id)
        .where(
            PaymentMatch.tenant_id == tenant_id,
            PaymentMatch.invoice_id == inv.id,
            PaymentMatch.state == MatchState.CONFIRMED.value,
        )
        .order_by(PaymentMatch.created_at.asc())
    ).all()

    tenders: list[POSReceiptTenderItem] = []
    pos_paid_santim = 0
    all_matched_santim = 0

    for pm, pl in match_rows:
        matched_amt = int(pm.matched_santim)
        all_matched_santim += matched_amt
        is_repay = (pl.row_key or "").startswith("repay_") or (pl.source_ref or "").upper().startswith("REPAY-")
        if is_repay:
            continue

        pos_paid_santim += matched_amt
        raw_method, ref = _extract_method_and_ref(pl)
        norm_method, lbl_en, lbl_am, status_en, status_am = _tender_labels(raw_method, pl.evidence_level)
        tenders.append(
            POSReceiptTenderItem(
                method=norm_method,
                label_en=lbl_en,
                label_am=lbl_am,
                amount_santim=matched_amt,
                reference=ref,
                evidence_level=pl.evidence_level,
                status_label_en=status_en,
                status_label_am=status_am,
            )
        )

    credit_added_santim = max(0, int(inv.amount_santim) - pos_paid_santim)
    if credit_added_santim > 0:
        _, c_lbl_en, c_lbl_am, c_stat_en, c_stat_am = _tender_labels("credit", None)
        tenders.append(
            POSReceiptTenderItem(
                method="credit",
                label_en=c_lbl_en,
                label_am=c_lbl_am,
                amount_santim=credit_added_santim,
                reference=None,
                evidence_level=None,
                status_label_en=c_stat_en,
                status_label_am=c_stat_am,
            )
        )

    invoice_remaining_santim = (
        0
        if inv.state in (InvoiceState.SETTLED.value, InvoiceState.VOID.value)
        else max(0, int(inv.amount_santim) - all_matched_santim)
    )
    customer_open_balance_santim = _compute_customer_open_balance_santim(session, tenant_id, retailer.id)

    text_bi, text_am, text_en, escpos_lines = _build_pos_texts_and_escpos(
        receipt_number=inv.invoice_number,
        eat_formatted=date_time_eat_formatted,
        shop_name=shop_name,
        shop_phone=shop_phone,
        shop_tin=shop_tin,
        customer_name=retailer.name,
        items=items,
        subtotal_santim=subtotal_santim,
        discount_santim=discount_santim,
        total_santim=int(inv.amount_santim),
        tenders=tenders,
        customer_open_balance_santim=customer_open_balance_santim,
    )

    return POSReceiptData(
        invoice_id=inv.id,
        receipt_number=inv.invoice_number,
        date_time_iso=date_time_iso,
        date_time_eat_formatted=date_time_eat_formatted,
        shop_name=shop_name,
        shop_phone=shop_phone,
        shop_tin=shop_tin,
        customer_id=retailer.id,
        customer_name=retailer.name,
        customer_phone=retailer.phone,
        items=items,
        subtotal_santim=subtotal_santim,
        discount_santim=discount_santim,
        total_santim=int(inv.amount_santim),
        tenders=tenders,
        credit_added_santim=credit_added_santim,
        invoice_remaining_santim=invoice_remaining_santim,
        customer_open_balance_santim=customer_open_balance_santim,
        text_bilingual=text_bi,
        text_am=text_am,
        text_en=text_en,
        escpos_lines=escpos_lines,
    )


def _resolve_repayment_line_and_event(
    session: Session,
    tenant_id: uuid.UUID,
    lookup_key: str,
) -> tuple[PaymentLine, Event | None]:
    clean = lookup_key.strip()
    if not clean:
        raise ReceiptNotFoundError("Repayment identifier is empty.")

    line: PaymentLine | None = None
    event: Event | None = None

    try:
        parsed_uuid = uuid.UUID(clean)
    except ValueError:
        parsed_uuid = None

    if parsed_uuid is not None:
        line = session.execute(
            select(PaymentLine).where(
                PaymentLine.tenant_id == tenant_id,
                PaymentLine.id == parsed_uuid,
            )
        ).scalar_one_or_none()
        if not line:
            # Allow lookup by Event UUID (`credit.repayment_recorded`)
            event = session.execute(
                select(Event).where(
                    Event.tenant_id == tenant_id,
                    Event.id == parsed_uuid,
                    Event.event_type == "credit.repayment_recorded",
                )
            ).scalar_one_or_none()
            if event and isinstance(event.payload, dict) and event.payload.get("repayment_id"):
                line = session.execute(
                    select(PaymentLine).where(
                        PaymentLine.tenant_id == tenant_id,
                        PaymentLine.id == uuid.UUID(event.payload["repayment_id"]),
                    )
                ).scalar_one_or_none()
    else:
        line = session.execute(
            select(PaymentLine).where(
                PaymentLine.tenant_id == tenant_id,
                (PaymentLine.row_key == f"repay_{clean}") | (PaymentLine.source_ref == clean),
            )
        ).scalars().first()

    if not line:
        raise ReceiptNotFoundError(f"Repayment '{clean}' not found.")

    if event is None:
        candidate_events = session.execute(
            select(Event)
            .where(
                Event.tenant_id == tenant_id,
                Event.event_type == "credit.repayment_recorded",
            )
            .order_by(Event.created_at.desc())
        ).scalars().all()
        line_id_str = str(line.id)
        for ev in candidate_events:
            if (ev.payload or {}).get("repayment_id") == line_id_str:
                event = ev
                break

    is_repayment_line = (
        event is not None
        or (line.row_key or "").startswith("repay_")
        or (line.source_ref or "").upper().startswith("REPAY-")
    )
    if not is_repayment_line:
        raise ReceiptNotFoundError(f"Payment line '{clean}' is not a credit repayment.")

    return line, event


def build_repayment_receipt(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    payment_line_or_ref: str,
) -> RepaymentReceiptData:
    """Build canonical bilingual credit repayment receipt from ledger records."""
    set_tenant(session, tenant_id)

    line, ev = _resolve_repayment_line_and_event(session, tenant_id, payment_line_or_ref)
    shop_name, shop_phone, shop_tin = _load_shop_metadata(session, tenant_id)
    date_time_iso, date_time_eat_formatted = format_eat_datetime(line.created_at)

    match_rows = session.execute(
        select(PaymentMatch, Invoice)
        .join(Invoice, PaymentMatch.invoice_id == Invoice.id)
        .where(
            PaymentMatch.tenant_id == tenant_id,
            PaymentMatch.payment_line_id == line.id,
            PaymentMatch.state == MatchState.CONFIRMED.value,
        )
        .order_by(PaymentMatch.created_at.asc())
    ).all()

    retailer: Retailer | None = None
    if ev is not None:
        retailer = session.execute(
            select(Retailer).where(
                Retailer.tenant_id == tenant_id,
                Retailer.id == ev.aggregate_id,
            )
        ).scalar_one_or_none()

    if not retailer and match_rows:
        first_inv = match_rows[0][1]
        retailer = session.execute(
            select(Retailer).where(
                Retailer.tenant_id == tenant_id,
                Retailer.id == first_inv.retailer_id,
            )
        ).scalar_one_or_none()

    if not retailer:
        raise ReceiptNotFoundError(f"Customer for repayment {line.id} not found.")

    # Compute remaining and previous balance deterministically in santim
    inv_ids = [inv.id for _, inv in match_rows]
    inv_paid_totals: dict[uuid.UUID, int] = {}
    if inv_ids:
        totals_rows = session.execute(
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
        inv_paid_totals = {r[0]: int(r[1]) for r in totals_rows}

    allocations: list[RepaymentReceiptAllocation] = []
    matched_sum = 0
    ev_allocs_by_id: dict[str, dict] = {}
    if ev and isinstance(ev.payload, dict):
        for a in ev.payload.get("allocations") or []:
            if "invoice_id" in a:
                ev_allocs_by_id[str(a["invoice_id"])] = a

    for pm, inv in match_rows:
        matched_amt = int(pm.matched_santim)
        matched_sum += matched_amt
        ev_alloc = ev_allocs_by_id.get(str(inv.id))
        if ev_alloc and "remaining_santim" in ev_alloc:
            rem_santim = int(ev_alloc["remaining_santim"])
            inv_state = str(ev_alloc.get("state", inv.state))
        else:
            rem_santim = max(0, int(inv.amount_santim) - inv_paid_totals.get(inv.id, matched_amt))
            inv_state = inv.state
        allocations.append(
            RepaymentReceiptAllocation(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                allocated_santim=matched_amt,
                remaining_santim=rem_santim,
                state=inv_state,
            )
        )

    amount_paid_santim = int(line.amount_santim)
    if ev and isinstance(ev.payload, dict) and ev.payload.get("customer_outstanding_santim") is not None:
        remaining_balance_santim = int(ev.payload["customer_outstanding_santim"])
        unallocated = int(ev.payload.get("remaining_unallocated_santim", 0))
        applied_santim = max(0, amount_paid_santim - unallocated)
        previous_balance_santim = remaining_balance_santim + applied_santim
    else:
        remaining_balance_santim = _compute_customer_open_balance_santim(session, tenant_id, retailer.id)
        previous_balance_santim = remaining_balance_santim + matched_sum

    payment_method = "cash"
    reference: str | None = None
    notes: str | None = None
    if ev and isinstance(ev.payload, dict):
        payment_method = str(ev.payload.get("payment_method") or "cash")
        ref_val = ev.payload.get("reference")
        reference = str(ref_val) if ref_val else None
    else:
        payment_method, reference = _extract_method_and_ref(line)

    raw_note = (line.raw_reference or "").strip()
    if raw_note and not raw_note.lower().startswith("customer repayment via "):
        notes = raw_note

    receipt_number = f"RCP-PAY-{str(line.id)[:8].upper()}"

    text_bi, text_am, text_en, escpos_lines = _build_repayment_texts_and_escpos(
        receipt_number=receipt_number,
        eat_formatted=date_time_eat_formatted,
        shop_name=shop_name,
        shop_phone=shop_phone,
        shop_tin=shop_tin,
        customer_name=retailer.name,
        previous_balance_santim=previous_balance_santim,
        amount_paid_santim=amount_paid_santim,
        remaining_balance_santim=remaining_balance_santim,
        payment_method=payment_method,
        reference=reference,
        evidence_level=line.evidence_level,
        notes=notes,
    )

    return RepaymentReceiptData(
        repayment_id=line.id,
        receipt_number=receipt_number,
        date_time_iso=date_time_iso,
        date_time_eat_formatted=date_time_eat_formatted,
        shop_name=shop_name,
        shop_phone=shop_phone,
        shop_tin=shop_tin,
        customer_id=retailer.id,
        customer_name=retailer.name,
        customer_phone=retailer.phone,
        previous_balance_santim=previous_balance_santim,
        amount_paid_santim=amount_paid_santim,
        remaining_balance_santim=remaining_balance_santim,
        payment_method=payment_method,
        reference=reference,
        evidence_level=line.evidence_level,
        notes=notes,
        allocations=allocations,
        text_bilingual=text_bi,
        text_am=text_am,
        text_en=text_en,
        escpos_lines=escpos_lines,
    )


def log_receipt_share(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idempotency_key: str,
    receipt_type: str,
    resource_id: uuid.UUID,
    channel: str,
    language: str = "bilingual",
    has_recipient_phone: bool = False,
) -> ReceiptShareLogResult:
    """Append a deduplicated `receipt.shared` event after verifying tenant resource ownership."""
    set_tenant(session, tenant_id)

    clean_idemp = idempotency_key.strip()
    if not clean_idemp:
        raise InvalidReceiptShareError("idempotency_key cannot be empty.")

    clean_type = receipt_type.strip().lower()
    if clean_type not in VALID_RECEIPT_TYPES:
        raise InvalidReceiptShareError(f"Unsupported receipt_type '{receipt_type}'.")

    clean_channel = channel.strip().lower()
    if clean_channel not in VALID_SHARE_CHANNELS:
        raise InvalidReceiptShareError(f"Unsupported share channel '{channel}'.")

    clean_lang = language.strip().lower()
    if clean_lang not in VALID_RECEIPT_LANGUAGES:
        clean_lang = "bilingual"

    # Verify tenant ownership of receipt resource (Rule 3 & 8)
    receipt_number = ""
    if clean_type == "pos":
        inv = session.execute(
            select(Invoice).where(Invoice.tenant_id == tenant_id, Invoice.id == resource_id)
        ).scalar_one_or_none()
        if not inv:
            raise ReceiptNotFoundError(f"POS invoice {resource_id} not found.")
        aggregate_type = "invoice"
        aggregate_id = inv.id
        receipt_number = inv.invoice_number
    else:
        line, _ = _resolve_repayment_line_and_event(session, tenant_id, str(resource_id))
        aggregate_type = "payment_line"
        aggregate_id = line.id
        receipt_number = f"RCP-PAY-{str(line.id)[:8].upper()}"

    existing_events = session.execute(
        select(Event)
        .where(
            Event.tenant_id == tenant_id,
            Event.event_type == "receipt.shared",
            Event.aggregate_id == aggregate_id,
        )
        .order_by(Event.created_at.desc())
    ).scalars().all()
    for ev in existing_events:
        if (ev.payload or {}).get("idempotency_key") == clean_idemp:
            return ReceiptShareLogResult(
                event_id=ev.id,
                receipt_type=clean_type,
                resource_id=aggregate_id,
                channel=str((ev.payload or {}).get("channel") or clean_channel),
                language=str((ev.payload or {}).get("language") or clean_lang),
                is_idempotent_replay=True,
                logged_at=ev.created_at,
            )

    event = append_event(
        session,
        tenant_id=tenant_id,
        event_type="receipt.shared",
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        actor_id=user_id,
        payload={
            "idempotency_key": clean_idemp,
            "receipt_type": clean_type,
            "receipt_number": receipt_number,
            "channel": clean_channel,
            "language": clean_lang,
            "has_recipient_phone": has_recipient_phone,
        },
    )
    session.flush()

    return ReceiptShareLogResult(
        event_id=event.id,
        receipt_type=clean_type,
        resource_id=aggregate_id,
        channel=clean_channel,
        language=clean_lang,
        is_idempotent_replay=False,
        logged_at=event.created_at,
    )
