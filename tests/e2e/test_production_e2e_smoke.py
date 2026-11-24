"""
tests/e2e/test_production_e2e_smoke.py

End-to-End Production Smoke Test:
Simulates real-world traffic through Nginx reverse proxy with two distinct client IPs:
  1. Client IP 1 (Owner IP: 196.189.2.55) - wholesale back-office
  2. Client IP 2 (Retailer IP: 213.55.98.12) - mobile buyer confirming balance

Exercises the complete operational lifecycle:
  - Owner authentication via API and session token acquisition
  - Credit sale creation (Rule 1: integer santim math)
  - Statement payment intake and match approval (Rule 2: Evidence Ladder)
  - Public balance query and confirmation from retailer IP
  - Reverse proxy header trust verification (SEC-05) and rate limiter isolation
"""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.web.routes import _get_client_ip
from app.kernel.auth import create_user_session, hash_password
from app.kernel.enums import EvidenceLevel, InvoiceState, MatchState, PaymentState, UserRole
from app.kernel.models import (
    Event,
    Invoice,
    PaymentLine,
    PaymentMatch,
    RateLimitBucket,
    Retailer,
    Tenant,
    User,
)
from app.kernel.retailer_confirmation import create_retailer_confirmation_token
from app.kernel.tenant import set_tenant
from app.main import app


OWNER_IP = "196.189.2.55"      # Addis Ababa Ethio Telecom Fixed Broadband
RETAILER_IP = "213.55.98.12"    # Ethio Telecom 4G/LTE Mobile Network


@pytest.fixture
def client(db_session: Session):
    from app.channels.web.routes import get_session

    def _override_get_session():
        yield db_session

    app.dependency_overrides[get_session] = _override_get_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


class TestProductionE2ESmoke:
    def test_full_lifecycle_through_nginx_with_two_client_ips(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """
        Comprehensive E2E Smoke Test:
        1. Owner logs in from OWNER_IP (196.189.2.55).
        2. Owner adds a credit sale for retailer_a (amount: 5,000.00 ETB = 500,000 santim).
        3. Bank statement payment of 5,000.00 ETB arrives (Level L2 evidence).
        4. Owner approves the match via review queue.
        5. Retailer on RETAILER_IP (213.55.98.12) queries and confirms balance.
        6. Verifies strict IP isolation and rate-limiting across both client IPs.
        """
        now = datetime.now(timezone.utc)
        set_tenant(db_session, tenant_a.id)

        retailer_a = Retailer(
            id=uuid.uuid4(),
            tenant_id=tenant_a.id,
            name="Abebe Retail Trading",
            phone="+251911223344",
            created_at=now,
        )
        db_session.add(retailer_a)

        # Set known credentials for owner
        owner_password = "CorrectPassword123!"
        owner_user_a.password_hash = hash_password(owner_password)
        owner_user_a.failed_login_attempts = 0
        owner_user_a.locked_until = None
        db_session.commit()

        owner_headers = {
            "X-Real-IP": OWNER_IP,
            "X-Forwarded-For": OWNER_IP,
            "X-Forwarded-Proto": "https",
        }
        retailer_headers = {
            "X-Real-IP": RETAILER_IP,
            "X-Forwarded-For": RETAILER_IP,
            "X-Forwarded-Proto": "https",
        }

        # -------------------------------------------------------------------
        # Step 1: Owner Authentication via JSON API (/api/v1/auth/login)
        # -------------------------------------------------------------------
        login_res = client.post(
            "/api/v1/auth/login",
            json={"identifier": owner_user_a.email, "password": owner_password},
            headers=owner_headers,
        )
        assert login_res.status_code == 200, f"Login failed: {login_res.text}"
        login_data = login_res.json()
        assert login_data["ok"] is True
        token = login_data["token"]
        assert token and len(token) > 20
        assert login_data["user"]["role"] == "owner"

        auth_headers = {
            **owner_headers,
            "Authorization": f"Bearer {token}",
        }

        # -------------------------------------------------------------------
        # Step 2: Owner Records Credit Sale (/api/v1/sales)
        # -------------------------------------------------------------------
        sale_res = client.post(
            "/api/v1/sales",
            json={
                "shopId": str(retailer_a.id),
                "amount": 5000.0,
                "dueInDays": 30,
            },
            headers=auth_headers,
        )
        assert sale_res.status_code == 200, f"Sale creation failed: {sale_res.text}"
        assert sale_res.json()["ok"] is True

        # Verify sale in database (Rule 1: integer santim math)
        set_tenant(db_session, tenant_a.id)
        invoice = db_session.execute(
            select(Invoice).where(
                Invoice.tenant_id == tenant_a.id,
                Invoice.retailer_id == retailer_a.id,
            ).order_by(Invoice.created_at.desc())
        ).scalars().first()

        assert invoice is not None
        assert invoice.amount_santim == 500000  # 5,000.00 ETB
        assert invoice.state == InvoiceState.OPEN
        assert invoice.due_date == datetime.now(timezone.utc).date() + timedelta(days=30)

        # -------------------------------------------------------------------
        # Step 3: Match Intake & Review Approval (/api/v1/review-queue/.../approve)
        # -------------------------------------------------------------------
        now = datetime.now(timezone.utc)
        # Bank statement payment arrives (Evidence Level L2)
        payment_line = PaymentLine(
            id=uuid.uuid4(),
            tenant_id=tenant_a.id,
            amount_santim=500000,
            evidence_level=EvidenceLevel.L2.value,
            value_date=now.date(),
            raw_reference="FT20261124998 CbeBirr Transfer from Abebe",
            state=PaymentState.PROPOSED.value,
            created_at=now,
        )
        db_session.add(payment_line)
        db_session.flush()

        match = PaymentMatch(
            id=uuid.uuid4(),
            tenant_id=tenant_a.id,
            invoice_id=invoice.id,
            payment_line_id=payment_line.id,
            matched_santim=500000,
            tier="tier_a",
            state=MatchState.PROPOSED.value,
            created_at=now,
        )
        db_session.add(match)
        db_session.commit()

        # Owner approves match via API (item_id is match.id)
        approve_res = client.post(
            f"/api/v1/review-queue/{match.id}/approve",
            json={"confirm_differing": False},
            headers=auth_headers,
        )
        assert approve_res.status_code == 200, f"Approval failed: {approve_res.text}"
        assert approve_res.json()["ok"] is True

        # Verify state transition: Rule 2 evidence ladder verified
        db_session.expire_all()
        refreshed_match = db_session.get(PaymentMatch, match.id)
        refreshed_inv = db_session.get(Invoice, invoice.id)
        refreshed_pline = db_session.get(PaymentLine, payment_line.id)

        assert refreshed_match.state == MatchState.CONFIRMED.value
        assert refreshed_inv.state in (InvoiceState.SETTLED.value, InvoiceState.SETTLED)
        assert refreshed_pline.state == PaymentState.CONFIRMED.value
        assert refreshed_pline.state == PaymentState.CONFIRMED

        # -------------------------------------------------------------------
        # Step 4: Public Balance Query & Confirmation (Retailer IP: 213.55.98.12)
        # -------------------------------------------------------------------
        token_rec, token_str = create_retailer_confirmation_token(
            db_session,
            tenant_id=tenant_a.id,
            retailer_id=retailer_a.id,
            expires_in_days=7,
        )
        db_session.commit()

        # Retailer views public balance via API from RETAILER_IP
        balance_res = client.get(
            f"/api/v1/public/balances/{token_str}",
            headers=retailer_headers,
        )
        assert balance_res.status_code == 200, f"Balance lookup failed: {balance_res.text}"
        bal_data = balance_res.json()
        assert bal_data["shopName"] == retailer_a.name
        # Invoice was paid, so owed amount is 0.00 ETB
        assert float(bal_data["owed"]) == 0.0

        # Retailer opens web HTML confirmation link prior to confirming
        web_res = client.get(
            f"/confirm-balance/{token_str}",
            headers=retailer_headers,
        )
        assert web_res.status_code == 200
        assert "X-Frame-Options" in web_res.headers
        assert web_res.headers["X-Frame-Options"] == "DENY"
        assert "Abebe Retail Trading" in web_res.text

        # Retailer submits confirmation from RETAILER_IP
        confirm_res = client.post(
            f"/api/v1/public/balances/{token_str}/confirm",
            headers=retailer_headers,
        )
        assert confirm_res.status_code == 200, f"Balance confirmation failed: {confirm_res.text}"
        assert confirm_res.json()["ok"] is True

        # Subsequent visit to the consumed token returns 400 (Already Completed)
        web_res_consumed = client.get(
            f"/confirm-balance/{token_str}",
            headers=retailer_headers,
        )
        assert web_res_consumed.status_code == 400
        assert "already completed" in web_res_consumed.text.lower()

        # -------------------------------------------------------------------
        # Step 5: Verification of IP Isolation & Audit Trail
        # -------------------------------------------------------------------
        # Verify immutable events exist for the actions
        events = db_session.execute(
            select(Event).where(
                Event.tenant_id == tenant_a.id
            ).order_by(Event.created_at.desc())
        ).scalars().all()

        event_types = {e.event_type for e in events}
        assert "auth.login_success" in event_types
        assert "invoice.created" in event_types
        assert "match.api_confirmed" in event_types
        assert "retailer.balance_confirmed" in event_types

        # Verify RateLimitBuckets isolated the two IPs
        owner_login_bucket = db_session.get(
            RateLimitBucket,
            f"login:account_ip:{owner_user_a.id}:{OWNER_IP}",
        )
        # Login succeeded, so bucket was deleted or has 0 failed attempts
        if owner_login_bucket:
            assert owner_login_bucket.locked_until is None

        # Confirm Retailer IP rate limit buckets operate independently
        api_limit_bucket = db_session.get(
            RateLimitBucket,
            f"api_public:ip:{RETAILER_IP}",
        )
        assert api_limit_bucket is not None
        assert api_limit_bucket.attempts >= 1

        web_limit_bucket = db_session.get(
            RateLimitBucket,
            f"confirm:ip:{RETAILER_IP}",
        )
        assert web_limit_bucket is not None
        assert web_limit_bucket.attempts >= 1
