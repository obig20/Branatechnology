"""
tests/api/test_digital_verification_api.py

Integration tests for Telebirr & CBE Birr Payment Verification, Reference Deduplication,
Evidence Ladder Promotion, Unverified Payment Queue, and Digital Leakage BI Auditing.

Enforces:
  - Rule 1: Integer Santim BigInteger calculations.
  - Rule 2: Evidence Ladder (L4 unverified to L2 verified promotion).
  - Rule 3 & 8: Multi-Tenant RLS isolation.
  - Rule 4: Append-only audit events (payment.verified, payment.duplicate_flagged).
  - Anti-Replay: Duplicate digital references rejected with 409 Conflict.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kernel.digital_verification import (
    DuplicatePaymentReferenceError,
    InvalidReceiptError,
    parse_payment_receipt_text,
)
from app.kernel.enums import EvidenceLevel, PaymentState
from app.kernel.models import Event, PaymentLine, Tenant, User
from app.api.v1.formatting import etb_to_santim
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture
def auth_client_owner(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


@pytest.fixture
def auth_client_tenant_b(client: TestClient, db_session: Session, owner_user_b: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_b)
    return client


def test_parse_telebirr_english_and_amharic_receipts():
    """Verify local parsing of English and Amharic Telebirr SMS messages."""
    eng_text = (
        "You have received ETB 450.00 from KEBEDE TESFAYE (+251911234567) on 2026-11-24. "
        "Transaction number: TB9876543210. Current balance ETB 5,200.00."
    )
    p_eng = parse_payment_receipt_text(eng_text)
    assert p_eng.provider == "telebirr"
    assert p_eng.amount_santim == 45000  # 450.00 ETB
    assert p_eng.reference == "TB9876543210"
    assert p_eng.payer_phone == "+251911234567"
    assert p_eng.payer_name == "KEBEDE TESFAYE"
    assert p_eng.value_date == date(2026, 11, 24)

    am_text = "ከ አለሙ በቀለ (0912345678) 1,200.50 ብር በ 2026-11-24 ደርሶዎታል። የሂሳብ ቁጥር/ትራንዛክሽን: TB1234567890"
    p_am = parse_payment_receipt_text(am_text)
    assert p_am.provider == "telebirr"
    assert p_am.amount_santim == 120050  # 1,200.50 ETB
    assert p_am.reference == "TB1234567890"
    assert p_am.payer_name == "አለሙ በቀለ"
    assert p_am.payer_phone == "+251912345678"


def test_parse_cbe_mobile_receipt_and_bare_reference():
    """Verify local parsing of CBE transfer messages and bare references."""
    cbe_text = (
        "Dear customer, ETB 850.00 has been transferred from BIRUK TADESSE to your account 1000123456789. "
        "Txn ID: FT26329XX12 on 2026-11-24."
    )
    p_cbe = parse_payment_receipt_text(cbe_text)
    assert p_cbe.provider == "cbe"
    assert p_cbe.amount_santim == 85000
    assert p_cbe.reference == "FT26329XX12"

    # Bare reference code
    p_bare = parse_payment_receipt_text("FT9988776655")
    assert p_bare.provider == "cbe"
    assert p_bare.reference == "FT9988776655"


def test_verify_digital_payment_promotes_l4_to_l2(
    auth_client_owner: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
):
    """
    Submitting an SMS receipt matches an unverified L4 PaymentLine,
    promotes it to L2 confirmed evidence, and emits a payment.verified event.
    """
    set_tenant(db_session, tenant_a.id)
    today = datetime.now(timezone.utc).date()

    # Cashier recorded a 350.00 ETB telebirr tender without reference (L4)
    line = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        amount_santim=35000,
        value_date=today,
        evidence_level=EvidenceLevel.L4.value,
        state=PaymentState.CONFIRMED.value,
        source_ref="POS-TELEBIRR-PENDING",
        raw_reference="POS checkout tender via telebirr",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(line)
    db_session.commit()

    sms_receipt = (
        f"You have received ETB 350.00 from HELEN HAILE (+251922334455) on {today.isoformat()}. "
        "Transaction number: TB7788990011."
    )

    resp = auth_client_owner.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": sms_receipt},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["provider"] == "telebirr"
    assert data["reference"] == "TB7788990011"
    assert data["amountEtb"] == 350.0
    assert data["evidenceLevel"] == "L2"
    assert data["isAutoMatched"] is True
    assert data["paymentLineId"] == str(line.id)

    # Invariant checks in database
    db_session.expire_all()
    set_tenant(db_session, tenant_a.id)
    updated_line = db_session.get(PaymentLine, line.id)
    assert updated_line.evidence_level == EvidenceLevel.L2.value
    assert updated_line.raw_reference == "TB7788990011"

    # Audit event logged
    evt = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.aggregate_id == line.id,
            Event.event_type == "payment.verified",
        )
    ).scalar_one_or_none()
    assert evt is not None
    assert evt.payload["reference"] == "TB7788990011"
    assert evt.payload["amount_santim"] == 35000


def test_replay_reference_rejected_with_409_conflict(
    auth_client_owner: TestClient,
    db_session: Session,
    tenant_a: Tenant,
):
    """
    Prevent replay attack: Attempting to use the same transaction reference code
    twice returns 409 Conflict and records payment.duplicate_flagged.
    """
    ref_code = "TB_REPLAY_TEST_101"
    today = datetime.now(timezone.utc).date()

    # First verification creates an L2 line
    resp1 = auth_client_owner.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": f"You have received ETB 500.00 from KEBEDE. Transaction number: {ref_code}.",
        },
    )
    assert resp1.status_code == 200, resp1.text

    # Second attempt with identical reference must fail with 409 Conflict
    resp2 = auth_client_owner.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": f"You have received ETB 500.00 from FAKE USER. Transaction number: {ref_code}.",
        },
    )
    assert resp2.status_code == 409, resp2.text
    assert "already been verified" in resp2.json()["detail"]

    # Verify duplicate_flagged event exists
    set_tenant(db_session, tenant_a.id)
    evt = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "payment.duplicate_flagged",
        )
    ).scalars().first()
    assert evt is not None
    assert evt.payload["attempted_reference"] == ref_code


def test_unverified_queue_and_digital_leakage_audit_endpoints(
    auth_client_owner: TestClient,
    db_session: Session,
    tenant_a: Tenant,
):
    """
    Verify /payments/unverified-queue and /payments/digital-leakage-audit
    correctly calculate verified vs unverified volume and risk percentage.
    """
    set_tenant(db_session, tenant_a.id)
    today = datetime.now(timezone.utc).date()

    # 1. One verified L2 line (600 ETB)
    line_v = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        amount_santim=60000,
        value_date=today,
        evidence_level=EvidenceLevel.L2.value,
        state=PaymentState.CONFIRMED.value,
        source_ref="TELEBIRR-VERIFIED",
        raw_reference="TB_ALREADY_VERIFIED_999",
        created_at=datetime.now(timezone.utc),
    )
    # 2. Two unverified L4 lines (400 ETB and 200 ETB)
    line_u1 = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        amount_santim=40000,
        value_date=today,
        evidence_level=EvidenceLevel.L4.value,
        state=PaymentState.CONFIRMED.value,
        source_ref="POS-TELEBIRR-1",
        raw_reference="Unverified Telebirr transfer",
        created_at=datetime.now(timezone.utc),
    )
    line_u2 = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        amount_santim=20000,
        value_date=today,
        evidence_level=EvidenceLevel.L4.value,
        state=PaymentState.CONFIRMED.value,
        source_ref="POS-CBE-2",
        raw_reference="Unverified CBE Birr transfer",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add_all([line_v, line_u1, line_u2])
    db_session.commit()

    # GET /payments/unverified-queue
    resp_q = auth_client_owner.get("/api/v1/payments/unverified-queue")
    assert resp_q.status_code == 200, resp_q.text
    queue = resp_q.json()
    queue_ids = [item["paymentLineId"] for item in queue]
    assert str(line_u1.id) in queue_ids
    assert str(line_u2.id) in queue_ids
    assert str(line_v.id) not in queue_ids

    # GET /payments/digital-leakage-audit
    resp_audit = auth_client_owner.get("/api/v1/payments/digital-leakage-audit")
    assert resp_audit.status_code == 200, resp_audit.text
    audit = resp_audit.json()
    assert audit["totalDigitalVolumeEtb"] >= 1200.0
    assert audit["verifiedDigitalVolumeEtb"] >= 600.0
    assert audit["unverifiedDigitalVolumeEtb"] >= 600.0
    # Leakage risk should reflect unverified / total
    assert audit["leakageRiskRatePercent"] > 0.0
    assert len(audit["unverifiedLines"]) >= 2


def test_multi_tenant_isolation_for_digital_verification(
    auth_client_owner: TestClient,
    auth_client_tenant_b: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    tenant_b: Tenant,
):
    """
    Ensure Tenant B cannot view Tenant A's unverified queue or verify Tenant A's lines.
    """
    set_tenant(db_session, tenant_a.id)
    line_a = PaymentLine(
        id=uuid.uuid4(),
        tenant_id=tenant_a.id,
        amount_santim=75000,
        value_date=datetime.now(timezone.utc).date(),
        evidence_level=EvidenceLevel.L4.value,
        state=PaymentState.CONFIRMED.value,
        source_ref="POS-TELEBIRR-TENANT-A",
        raw_reference="Tenant A Telebirr",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(line_a)
    db_session.commit()

    # Tenant B requests unverified queue
    resp_b_q = auth_client_tenant_b.get("/api/v1/payments/unverified-queue")
    assert resp_b_q.status_code == 200
    queue_b = resp_b_q.json()
    assert str(line_a.id) not in [item["paymentLineId"] for item in queue_b]

    # Tenant B tries to verify Tenant A's line explicitly -> 404
    resp_b_verify = auth_client_tenant_b.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": "TB_ISOLATION_TEST_001",
            "paymentLineId": str(line_a.id),
        },
    )
    assert resp_b_verify.status_code == 404
