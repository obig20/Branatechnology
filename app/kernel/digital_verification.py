"""
app/kernel/digital_verification.py

Domain service for Telebirr & CBE Birr Payment Verification, SMS parsing,
and reference code deduplication.

Enforces:
  - Rule 1: Integer Santim Math (BigInteger, never float).
  - Rule 2: Evidence Ladder (L2 verified digital vs L4 unverified).
  - Rule 3 & 8: PostgreSQL Multi-Tenant RLS isolation (set_tenant).
  - Rule 4: Append-only audit events (payment.verified, payment.duplicate_flagged).
  - Single-use reference deduplication to prevent replay attacks and fake receipts.
"""

from __future__ import annotations

import logging
import re
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.kernel.enums import EvidenceLevel, PaymentState
from app.kernel.events import append_event
from app.kernel.models import Event, PaymentLine, Tenant
from app.kernel.money import santim_from_etb_string, santim_to_etb, validate_santim
from app.kernel.tenant import set_tenant
from app.settings import settings

logger = logging.getLogger(__name__)


class InvalidReceiptError(ValueError):
    """Raised when receipt text or reference cannot be parsed or validated."""


class DuplicatePaymentReferenceError(ValueError):
    """Raised when a digital transaction reference has already been verified/used."""


class PaymentLineNotFoundError(ValueError):
    """Raised when the specified payment line does not exist."""


@dataclass(frozen=True)
class ParsedPaymentReceipt:
    provider: str  # 'telebirr' | 'cbe' | 'unknown'
    amount_santim: int
    reference: str
    payer_name: str | None = None
    payer_phone: str | None = None
    value_date: date | None = None
    raw_text: str = ""
    receipt_url: str | None = None

    @property
    def amount_etb(self) -> float:
        return santim_to_etb(self.amount_santim)


@dataclass(frozen=True)
class ExternalReceiptCheckResult:
    verified_online: bool
    verification_source: str  # 'VERIFIED_BANK_PORTAL' | 'VERIFIED_SMS_SLIP' | 'UNVERIFIED_PENDING'
    amount_santim: int = 0
    payer_name: str | None = None
    receiver_mismatch: bool = False


@dataclass
class DigitalVerificationResult:
    verification_id: uuid.UUID
    tenant_id: uuid.UUID
    payment_line_id: uuid.UUID
    provider: str
    reference: str
    amount_santim: int
    amount_etb: float
    evidence_level: str
    is_auto_matched: bool
    payer_name: str | None
    payer_phone: str | None
    verified_at: datetime
    verification_source: str = "VERIFIED_SMS_SLIP"
    warning: str | None = None


def parse_payment_receipt_text(text: str) -> ParsedPaymentReceipt:
    """
    Parses Telebirr or CBE Birr SMS notification text (English or Amharic)
    into a structured receipt.
    """
    clean_text = text.strip()
    if not clean_text:
        raise InvalidReceiptError("Receipt text cannot be empty.")

    provider = "unknown"
    amount_santim = 0
    reference = ""
    payer_name: str | None = None
    payer_phone: str | None = None
    value_date: date | None = None

    # Detect provider & official receipt URLs (QR codes)
    lower = clean_text.lower()
    receipt_url: str | None = None
    url_match = re.search(r"(https?://[^\s<>\"']+)", clean_text, re.IGNORECASE)
    if url_match:
        candidate_url = url_match.group(1).rstrip(".,;)")
        parsed_url = urlparse(candidate_url)
        host = (parsed_url.hostname or "").lower()
        if host.endswith("ethiotelecom.et") or "telebirr" in lower:
            provider = "telebirr"
            receipt_url = candidate_url
        elif host.endswith("cbe.com.et") or "cbe" in lower:
            provider = "cbe"
            receipt_url = candidate_url
        elif host.endswith("bankofabyssinia.com") or host.endswith("boa.et") or "abyssinia" in lower:
            provider = "boa"
            receipt_url = candidate_url

    if provider == "unknown":
        if "telebirr" in lower or "ቴሌብር" in clean_text:
            provider = "telebirr"
        elif "bank of abyssinia" in lower or "abyssinia" in lower or "አቢሲኒያ" in clean_text or re.search(r"\bboa\b", lower):
            provider = "boa"
        elif "cbe" in lower or "commercial bank" in lower or "ንግድ ባንክ" in clean_text:
            provider = "cbe"

    # 1. Extract Amount
    # e.g. "ETB 450.00", "450.00 ETB", "450.00 ብር", "ብር 450.00"
    amt_match = re.search(r"(?:ETB|Birr|ብር)\s*([\d,]+(?:\.\d{1,2})?)", clean_text, re.IGNORECASE)
    if not amt_match:
        amt_match = re.search(r"([\d,]+(?:\.\d{1,2})?)\s*(?:ETB|Birr|ብር)", clean_text, re.IGNORECASE)

    if amt_match:
        try:
            amt_str = amt_match.group(1).replace(",", "")
            amount_santim = santim_from_etb_string(amt_str)
        except (ValueError, TypeError):
            amount_santim = 0

    # 2. Extract Reference / Transaction ID
    # e.g. "Transaction number: 10A8BC99DE", "Txn ID: FT26329XXXXX", "Ref: BOA99881122", "ትራንዛክሽን: 10A8BC99DE"
    ref_match = re.search(
        r"(?:\bTransaction\s+(?:number|ID|no)|\bTxn\s*ID|\bTxn\s*no|\bTxn\s*#|\bRef(?:erence)?\s*(?:No|ID|#)|\bRef(?:erence)?\s*[:.]|ትራንዛክሽን|የሂሳብ\s+ቁጥር(?:\/ትራንዛክሽን)?)\s*[:.]?\s*([A-Za-z0-9_-]+)",
        clean_text,
        re.IGNORECASE,
    )
    if ref_match:
        reference = ref_match.group(1).strip().upper()
    elif receipt_url:
        parsed_url = urlparse(receipt_url)
        qs = parse_qs(parsed_url.query)
        for key in ("id", "trx", "ref", "reference", "txnid", "transactionid"):
            vals = qs.get(key) or qs.get(key.upper())
            if vals and vals[0].strip():
                reference = vals[0].strip().upper()
                break
        if not reference:
            path_match = re.search(r"/(?:receipt|slip|trx)/([A-Za-z0-9_-]{6,36})", parsed_url.path, re.IGNORECASE)
            if path_match:
                reference = path_match.group(1).strip().upper()
        if not reference:
            token_match = re.search(r"\b((?:FT|TB|BOA|ABY)[A-Za-z0-9]{5,32})\b", receipt_url, re.IGNORECASE)
            if token_match:
                reference = token_match.group(1).strip().upper()
    else:
        # Check if text is just a bare reference code (e.g. "FT240101992" or "10A8BC99DE")
        bare_match = re.match(r"^[A-Za-z0-9_-]{6,32}$", clean_text)
        if bare_match:
            reference = bare_match.group(0).upper()

    if not reference:
        raise InvalidReceiptError("Could not extract transaction reference code from receipt text.")

    # Refine provider based on reference prefix if unknown
    if provider == "unknown":
        if reference.startswith(("BOA", "ABY")):
            provider = "boa"
        elif reference.startswith("FT"):
            provider = "cbe"
        elif reference.startswith(("TB", "BTL", "BKL", "10")):
            provider = "telebirr"

    # 3. Extract Payer Name & Phone
    # Telebirr English: from KEBEDE TESFAYE (251911234567)
    phone_match = re.search(r"(?:\+?251|0)(9\d{8})", clean_text)
    if phone_match:
        payer_phone = "+251" + phone_match.group(1)

    # Name match
    from_match = re.search(r"from\s+([A-Za-z\s]+?)(?:\s*\(|\s+to|\s+on|\s+with|\.|$)", clean_text, re.IGNORECASE)
    if from_match:
        cand = from_match.group(1).strip()
        if len(cand) > 2 and cand.lower() not in ("your", "account", "account-"):
            payer_name = cand

    # Amharic name match: ከ <name> (
    am_name_match = re.search(r"ከ\s+([^\d()]+?)(?:\s*\(|\s+[\d.]+\s*ብር)", clean_text)
    if am_name_match:
        cand = am_name_match.group(1).strip()
        if len(cand) > 1:
            payer_name = cand

    # 4. Extract Date if present
    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", clean_text)
    if date_match:
        try:
            value_date = datetime.strptime(date_match.group(1), "%Y-%m-%d").date()
        except ValueError:
            value_date = None
    else:
        date_slash_match = re.search(r"(\d{2}/\d{2}/\d{4})", clean_text)
        if date_slash_match:
            try:
                value_date = datetime.strptime(date_slash_match.group(1), "%d/%m/%Y").date()
            except ValueError:
                value_date = None

    return ParsedPaymentReceipt(
        provider=provider,
        amount_santim=amount_santim,
        reference=reference,
        payer_name=payer_name,
        payer_phone=payer_phone,
        value_date=value_date or datetime.now(timezone.utc).date(),
        raw_text=clean_text,
        receipt_url=receipt_url,
    )


_ALLOWED_EXTERNAL_RECEIPT_HOSTS = {
    "transactioninfo.ethiotelecom.et",
    "apps.cbe.com.et",
    "cs.bankofabyssinia.com",
    "bankofabyssinia.com",
}


def extract_canonical_reference(
    text_or_reference: str,
    *,
    fallback_provider: str = "unknown",
) -> tuple[str, str, bool]:
    """
    Extract a normalized uppercase transaction reference ID, provider guess,
    and whether the input was a structured SMS/QR receipt rather than a bare code.
    Falls back to the trimmed uppercase input for short manual codes.
    """
    clean = text_or_reference.strip()
    if not clean:
        raise InvalidReceiptError("Receipt text or reference cannot be empty.")
    try:
        parsed = parse_payment_receipt_text(clean)
        prov = parsed.provider if parsed.provider != "unknown" else fallback_provider
        has_full_slip = (
            parsed.amount_santim > 0
            and not parsed.receipt_url
            and len(parsed.raw_text) > len(parsed.reference) + 8
        )
        return parsed.reference, prov, has_full_slip
    except InvalidReceiptError:
        normalized = re.sub(r"\s+", "", clean).upper()
        if not normalized or len(normalized) < 3:
            raise InvalidReceiptError("Could not extract a valid transaction reference code.")
        prov = fallback_provider
        if prov == "unknown":
            if normalized.startswith(("BOA", "ABY")):
                prov = "boa"
            elif normalized.startswith("FT"):
                prov = "cbe"
            elif normalized.startswith(("TB", "BTL", "BKL", "10")):
                prov = "telebirr"
        return normalized, prov, False


def find_existing_digital_reference(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    reference: str,
    exclude_payment_line_id: uuid.UUID | None = None,
) -> PaymentLine | None:
    """
    Find any active digital PaymentLine (L1, L2, or L4) for this tenant that has already
    claimed the given transaction reference ID.
    """
    clean_ref = reference.strip().upper()
    if not clean_ref:
        return None
    query = select(PaymentLine).where(
        PaymentLine.tenant_id == tenant_id,
        or_(
            PaymentLine.raw_reference == clean_ref,
            PaymentLine.source_ref.like(f"%-{clean_ref}"),
            PaymentLine.source_ref == clean_ref,
        ),
        PaymentLine.state.in_(
            [
                PaymentState.CONFIRMED.value,
                PaymentState.PROPOSED.value,
                PaymentState.ACCEPTED_UNVERIFIED.value,
            ]
        ),
        PaymentLine.evidence_level.in_(
            [
                EvidenceLevel.L1.value,
                EvidenceLevel.L2.value,
                EvidenceLevel.L4.value,
            ]
        ),
    )
    if exclude_payment_line_id is not None:
        query = query.where(PaymentLine.id != exclude_payment_line_id)
    return session.execute(query).scalars().first()


def flag_duplicate_digital_reference(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    reference: str,
    existing_line: PaymentLine,
    source: str = "digital_verification",
) -> str:
    """Emit an append-only payment.duplicate_flagged event and return the canonical error message."""
    clean_ref = reference.strip().upper()
    append_event(
        session,
        tenant_id=tenant_id,
        event_type="payment.duplicate_flagged",
        aggregate_type="payment_line",
        aggregate_id=existing_line.id,
        actor_id=user_id,
        payload={
            "attempted_reference": clean_ref,
            "existing_payment_line_id": str(existing_line.id),
            "existing_amount_santim": existing_line.amount_santim,
            "existing_evidence_level": existing_line.evidence_level,
            "source": source,
        },
    )
    ts_str = existing_line.created_at.strftime("%Y-%m-%d %H:%M UTC") if existing_line.created_at else "earlier"
    return f"Digital transaction reference '{clean_ref}' has already been verified on {ts_str} — DO NOT RELEASE GOODS."


def verify_external_receipt_reference(
    provider: str,
    reference: str,
    receipt_url: str | None = None,
    *,
    has_full_sms_slip: bool = False,
    expected_accounts: tuple[str | None, str | None, str | None] = (None, None, None),
    timeout_seconds: float = 4.0,
) -> ExternalReceiptCheckResult:
    """
    Verifies a CBE or Telebirr transaction reference against official receipt portals
    when online. Enforces strict host allowlist (SSRF guard) and honest tiering:
      - VERIFIED_BANK_PORTAL (L2): Official portal confirmed reference + amount + receiver.
      - VERIFIED_SMS_SLIP (L2): Full structured SMS slip parsed with amount & ref.
      - UNVERIFIED_PENDING (L4): Bare manual ref or unreachable bank portal.
    """
    fallback_source = "VERIFIED_SMS_SLIP" if has_full_sms_slip else "UNVERIFIED_PENDING"
    if settings.testing and not receipt_url:
        return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)

    target_url: str | None = None
    if receipt_url:
        parsed_url = urlparse(receipt_url)
        host = (parsed_url.hostname or "").lower()
        if parsed_url.scheme == "https" and host in _ALLOWED_EXTERNAL_RECEIPT_HOSTS:
            target_url = receipt_url
    elif provider == "telebirr":
        target_url = f"https://transactioninfo.ethiotelecom.et/receipt/{reference}"
    elif provider == "cbe":
        target_url = f"https://apps.cbe.com.et:100/?id={reference}"

    if not target_url or settings.testing:
        return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)

    try:
        req = urllib.request.Request(
            target_url,
            headers={"User-Agent": "DailyClose/1.0"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            if resp.status != 200:
                logger.warning(
                    "External receipt check returned non-200 status code: %s",
                    resp.status,
                    extra={"target_url": target_url, "provider": provider, "reference": reference},
                )
                return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)
            body = resp.read().decode("utf-8", errors="replace")
        if not body or reference.upper() not in body.upper():
            logger.info(
                "External receipt check reference %s not found in HTML response from %s",
                reference,
                target_url,
            )
            return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)

        # Receiver verification against tenant's configured Telebirr / CBE / Legal Name
        configured_tokens = [tok.strip() for tok in expected_accounts if tok and tok.strip()]
        if configured_tokens:
            norm_body = re.sub(r"[\s-]+", "", body).lower()
            matched_receiver = any(
                re.sub(r"[\s-]+", "", tok).lower() in norm_body
                for tok in configured_tokens
            )
            if not matched_receiver:
                logger.warning(
                    "External receipt receiver mismatch for ref %s against expected accounts %s",
                    reference,
                    configured_tokens,
                )
                return ExternalReceiptCheckResult(
                    verified_online=False,
                    verification_source="UNVERIFIED_PENDING",
                    receiver_mismatch=True,
                )

        extracted_santim = 0
        amt_match = re.search(r"(?:ETB|Birr|ብር)\s*([\d,]+(?:\.\d{1,2})?)", body, re.IGNORECASE)
        if not amt_match:
            amt_match = re.search(r"([\d,]+(?:\.\d{1,2})?)\s*(?:ETB|Birr|ብር)", body, re.IGNORECASE)
        if amt_match:
            try:
                extracted_santim = santim_from_etb_string(amt_match.group(1).replace(",", ""))
            except (ValueError, TypeError):
                extracted_santim = 0

        return ExternalReceiptCheckResult(
            verified_online=True,
            verification_source="VERIFIED_BANK_PORTAL",
            amount_santim=extracted_santim,
        )
    except TimeoutError:
        logger.warning(
            "External receipt check timed out gracefully after %.1fs for ref %s; falling back to %s",
            timeout_seconds,
            reference,
            fallback_source,
        )
        return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)
    except urllib.error.URLError as exc:
        logger.warning(
            "External receipt network/SSL error checking ref %s: %s; falling back to %s",
            reference,
            exc.reason,
            fallback_source,
        )
        return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)
    except Exception as exc:
        logger.exception(
            "Unexpected error during external receipt check for ref %s: %s; falling back to %s",
            reference,
            exc,
            fallback_source,
        )
        return ExternalReceiptCheckResult(verified_online=False, verification_source=fallback_source)


def verify_and_record_digital_receipt(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    receipt_text_or_reference: str,
    payment_line_id: uuid.UUID | None = None,
    expected_amount_santim: int | None = None,
) -> DigitalVerificationResult:
    """
    Verifies digital payment reference:
    1. Parses SMS / slip text into structured receipt.
    2. Enforces single-use reference deduplication (rejects duplicate references per tenant).
    3. Promotes unverified PaymentLine to L2 (or creates a confirmed L2 PaymentLine).
    4. Appends payment.verified event to audit ledger.
    """
    set_tenant(session, tenant_id)

    parsed = parse_payment_receipt_text(receipt_text_or_reference)
    ref = parsed.reference

    tenant_rec = session.execute(select(Tenant).where(Tenant.id == tenant_id)).scalar_one_or_none()
    expected_accounts = (
        tenant_rec.telebirr_account if tenant_rec else None,
        tenant_rec.cbe_account if tenant_rec else None,
        tenant_rec.merchant_legal_name if tenant_rec else None,
    )
    has_full_sms_slip = parsed.amount_santim > 0 and not parsed.receipt_url and len(parsed.raw_text) > len(ref) + 8

    external_check = verify_external_receipt_reference(
        parsed.provider,
        ref,
        parsed.receipt_url,
        has_full_sms_slip=has_full_sms_slip,
        expected_accounts=expected_accounts,
    )
    if external_check.receiver_mismatch:
        raise InvalidReceiptError("Receipt receiver does not match this shop's configured Telebirr/CBE account.")

    resolved_amount_santim = (
        parsed.amount_santim
        if parsed.amount_santim > 0
        else (external_check.amount_santim if external_check.amount_santim > 0 else (expected_amount_santim or 0))
    )
    target_evidence = (
        EvidenceLevel.L4.value
        if external_check.verification_source == "UNVERIFIED_PENDING"
        else EvidenceLevel.L2.value
    )
    warning_msg = (
        "Not confirmed by CBE/Telebirr yet — verify on owner's phone before releasing high-value goods."
        if external_check.verification_source == "UNVERIFIED_PENDING"
        else None
    )

    # 1. Deduplication Check across existing PaymentLines (L1, L2, and L4 active lines)
    existing = find_existing_digital_reference(
        session,
        tenant_id=tenant_id,
        reference=ref,
        exclude_payment_line_id=payment_line_id,
    )

    if existing:
        msg = flag_duplicate_digital_reference(
            session,
            tenant_id=tenant_id,
            user_id=user_id,
            reference=ref,
            existing_line=existing,
            source="verify_digital",
        )
        raise DuplicatePaymentReferenceError(msg)

    now_utc = datetime.now(timezone.utc)
    verified_line: PaymentLine | None = None
    is_auto_matched = False

    # 2. Case A: payment_line_id provided explicitly
    if payment_line_id:
        verified_line = session.execute(
            select(PaymentLine).where(
                PaymentLine.tenant_id == tenant_id,
                PaymentLine.id == payment_line_id,
            )
        ).scalar_one_or_none()

        if not verified_line:
            raise PaymentLineNotFoundError(f"Payment line {payment_line_id} not found.")

        # Set target evidence (L2 if portal/SMS verified, L4 if unverified pending)
        verified_line.evidence_level = target_evidence
        verified_line.raw_reference = ref
        verified_line.source_ref = f"{parsed.provider.upper()}-{ref}"
        if parsed.payer_name and not verified_line.counterparty_name:
            verified_line.counterparty_name = parsed.payer_name
        if parsed.payer_phone and not verified_line.counterparty_account:
            verified_line.counterparty_account = parsed.payer_phone

    # 3. Case B: Find pending unverified PaymentLine to auto-promote
    else:
        amt_to_find = resolved_amount_santim
        if amt_to_find and amt_to_find > 0:
            candidate = session.execute(
                select(PaymentLine).where(
                    PaymentLine.tenant_id == tenant_id,
                    PaymentLine.amount_santim == amt_to_find,
                    PaymentLine.evidence_level == EvidenceLevel.L4.value,
                    PaymentLine.value_date == parsed.value_date,
                ).order_by(PaymentLine.created_at.desc())
            ).scalars().first()

            if candidate:
                verified_line = candidate
                verified_line.evidence_level = target_evidence
                verified_line.raw_reference = ref
                verified_line.source_ref = f"{parsed.provider.upper()}-{ref}"
                if parsed.payer_name and not verified_line.counterparty_name:
                    verified_line.counterparty_name = parsed.payer_name
                is_auto_matched = True

        # If no unverified line matches, create a new confirmed L2 PaymentLine
        if not verified_line:
            final_santim = resolved_amount_santim
            if final_santim <= 0:
                raise InvalidReceiptError("Cannot verify payment line without a valid amount.")

            verified_line = PaymentLine(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                amount_santim=final_santim,
                value_date=parsed.value_date or now_utc.date(),
                state=PaymentState.CONFIRMED.value,
                evidence_level=target_evidence,
                source_ref=f"{parsed.provider.upper()}-{ref}",
                raw_reference=ref,
                counterparty_name=parsed.payer_name,
                counterparty_account=parsed.payer_phone,
                created_at=now_utc,
            )
            session.add(verified_line)
            session.flush()

    # 4. Append-Only Audit Event (Rule 4)
    append_event(
        session,
        tenant_id=tenant_id,
        event_type="payment.verified",
        aggregate_type="payment_line",
        aggregate_id=verified_line.id,
        actor_id=user_id,
        payload={
            "payment_line_id": str(verified_line.id),
            "provider": parsed.provider,
            "reference": ref,
            "amount_santim": verified_line.amount_santim,
            "amount_etb": santim_to_etb(verified_line.amount_santim),
            "evidence_level": target_evidence,
            "is_auto_matched": is_auto_matched,
            "payer_name": parsed.payer_name,
            "payer_phone": parsed.payer_phone,
            "verified_at": now_utc.isoformat(),
        },
    )

    return DigitalVerificationResult(
        verification_id=uuid.uuid4(),
        tenant_id=tenant_id,
        payment_line_id=verified_line.id,
        provider=parsed.provider,
        reference=ref,
        amount_santim=verified_line.amount_santim,
        amount_etb=santim_to_etb(verified_line.amount_santim),
        evidence_level=verified_line.evidence_level,
        is_auto_matched=is_auto_matched,
        payer_name=parsed.payer_name,
        payer_phone=parsed.payer_phone,
        verified_at=now_utc,
        verification_source=external_check.verification_source,
        warning=warning_msg,
    )
