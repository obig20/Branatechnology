"""
app/reports/digital_leakage_audit.py

Business Intelligence & Decision Support service for Digital Payment Leakage and
Unverified Transfer Auditing (Telebirr & CBE Birr).

Read-only queries to compute:
  - Total digital volume (santim and ETB)
  - Verified digital volume (EvidenceLevel.L2)
  - Unverified digital volume (EvidenceLevel.L4)
  - Digital leakage risk rate percentage
  - Actionable unverified payment queue for merchant/cashier review

Enforces:
  - Rule 1: Integer Santim Math (BigInteger, never float).
  - Rule 2: Evidence Ladder (L2 verified digital vs L4 unverified).
  - Rule 3 & 8: PostgreSQL Multi-Tenant RLS isolation (set_tenant).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.kernel.enums import EvidenceLevel, PaymentState
from app.kernel.models import PaymentLine
from app.kernel.money import santim_to_etb, validate_santim
from app.kernel.tenant import set_tenant


@dataclass
class UnverifiedPaymentItem:
    payment_line_id: uuid.UUID
    amount_santim: int
    amount_etb: float
    value_date: date
    source_ref: str | None
    raw_reference: str | None
    counterparty_name: str | None
    counterparty_account: str | None
    provider_guess: str  # 'telebirr' | 'cbe' | 'other'
    created_at: datetime


@dataclass
class DigitalLeakageAudit:
    as_of_date: date | None
    tenant_id: uuid.UUID
    total_digital_volume_santim: int
    total_digital_volume_etb: float
    verified_digital_volume_santim: int
    verified_digital_volume_etb: float
    unverified_digital_volume_santim: int
    unverified_digital_volume_etb: float
    leakage_risk_rate_percent: float
    verified_count: int
    unverified_count: int
    unverified_lines: list[UnverifiedPaymentItem]


def _guess_digital_provider(text: str | None) -> str:
    if not text:
        return "other"
    lower = text.lower()
    if "telebirr" in lower or "tb" in lower or "ቴሌብር" in text:
        return "telebirr"
    if "boa" in lower or "abyssinia" in lower or "አቢሲኒያ" in text:
        return "boa"
    if "cbe" in lower or "ንግድ ባንክ" in text:
        return "cbe"
    return "other"


def compute_digital_leakage_audit(
    session: Session,
    tenant_id: uuid.UUID,
    as_of_date: date | None = None,
) -> DigitalLeakageAudit:
    """
    Computes digital leakage and unverified payment metrics for the tenant.
    All math executed strictly in integer santim before ETB conversion.
    """
    set_tenant(session, tenant_id)

    query = select(PaymentLine).where(PaymentLine.tenant_id == tenant_id)
    if as_of_date:
        query = query.where(PaymentLine.value_date == as_of_date)

    query = query.order_by(PaymentLine.created_at.desc())
    lines = session.execute(query).scalars().all()

    total_santim = 0
    verified_santim = 0
    unverified_santim = 0
    verified_count = 0
    unverified_count = 0
    unverified_items: list[UnverifiedPaymentItem] = []

    for line in lines:
        ref_text = f"{line.source_ref or ''} {line.raw_reference or ''}"
        is_digital = (
            line.evidence_level in (EvidenceLevel.L2.value, EvidenceLevel.L4.value)
            or any(
                k in ref_text.lower()
                for k in (
                    "telebirr",
                    "cbe",
                    "cbebirr",
                    "cbe_birr",
                    "boa",
                    "abyssinia",
                    "tb-",
                    "pos-tb",
                    "pos-telebirr",
                    "pos-cbe",
                    "pos-boa",
                )
            )
        )

        if not is_digital:
            continue

        validate_santim(line.amount_santim)
        total_santim += line.amount_santim

        if line.evidence_level == EvidenceLevel.L2.value:
            verified_santim += line.amount_santim
            verified_count += 1
        else:
            unverified_santim += line.amount_santim
            unverified_count += 1
            provider_guess = _guess_digital_provider(ref_text)
            unverified_items.append(
                UnverifiedPaymentItem(
                    payment_line_id=line.id,
                    amount_santim=line.amount_santim,
                    amount_etb=santim_to_etb(line.amount_santim),
                    value_date=line.value_date,
                    source_ref=line.source_ref,
                    raw_reference=line.raw_reference,
                    counterparty_name=line.counterparty_name,
                    counterparty_account=line.counterparty_account,
                    provider_guess=provider_guess,
                    created_at=line.created_at,
                )
            )

    risk_percent = (
        round((unverified_santim / total_santim) * 100.0, 2)
        if total_santim > 0
        else 0.0
    )

    return DigitalLeakageAudit(
        as_of_date=as_of_date,
        tenant_id=tenant_id,
        total_digital_volume_santim=total_santim,
        total_digital_volume_etb=santim_to_etb(total_santim),
        verified_digital_volume_santim=verified_santim,
        verified_digital_volume_etb=santim_to_etb(verified_santim),
        unverified_digital_volume_santim=unverified_santim,
        unverified_digital_volume_etb=santim_to_etb(unverified_santim),
        leakage_risk_rate_percent=risk_percent,
        verified_count=verified_count,
        unverified_count=unverified_count,
        unverified_lines=unverified_items,
    )
