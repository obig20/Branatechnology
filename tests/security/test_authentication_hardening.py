"""
tests/security/test_authentication_hardening.py

Exhaustive verification of authentication and tenant hardening:
1. Tenant Identity Cannot Be Spoofed:
   - Forged X-Tenant-ID headers, query params, or body fields are ignored or rejected.
2. Cashier Role Restrictions:
   - Cashier cannot call any owner-only route or Telegram handler.
3. Automated Route Sweep:
   - Every non-public route automatically rejects unauthenticated requests with HTTP 401.
4. CSRF Protection:
   - State-changing requests without a valid CSRF synchronizer token return HTTP 403.
5. Session Lifecycle:
   - Idle timeout, absolute expiry, logout, and token reuse rejection.
6. Persistent Rate Limiting & Account Lockout:
   - Survives restarts and multi-worker setups (persisted in PostgreSQL).
   - 5 consecutive failures triggers 15-minute account lockout.
7. Cross-Tenant Data Isolation:
   - Guessing IDs of another tenant returns HTTP 404 / access denied.
8. Deactivated User Immediate Revocation:
   - Deactivating a user immediately terminates their active sessions and blocks requests.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.channels.telegram.auth import generate_invite_code, redeem_invite_code
from app.channels.telegram.bot import handle_approve_callback, handle_review, handle_unverified_callback
from app.channels.web.auth_deps import SESSION_COOKIE_NAME
from app.channels.web.routes import _get_client_ip, get_session
from app.kernel.auth import (
    AccountLockedError,
    COMMON_TRIVIAL_PASSWORDS,
    create_user_session,
    generate_csrf_token,
    hash_password,
    terminate_session,
    validate_password_rules,
    validate_session_token,
)
from app.kernel.enums import EvidenceLevel, InvoiceState, MatchState, PaymentState, UserRole
from app.kernel.models import (
    Event,
    ImportBatch,
    Invoice,
    PaymentLine,
    PaymentMatch,
    RateLimitBucket,
    Retailer,
    Session as SessionModel,
    Tenant,
    User,
)
from app.kernel.persistent_rate_limit import (
    check_persistent_rate_limit,
    check_user_soft_throttle,
    is_account_locked_for_request,
    lock_user_globally,
    record_failed_login,
    record_successful_login,
)
from app.kernel.sales import record_credit_sale
from app.kernel.tenant import set_tenant
from app.main import app
from app.settings import settings
from tests.conftest import authenticate_client


@pytest.fixture
def client(db_session: Session):
    def _override_get_session():
        yield db_session

    app.dependency_overrides[get_session] = _override_get_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 1. Tenant Identity Cannot Be Spoofed
# ---------------------------------------------------------------------------
class TestTenantSpoofingResistance:
    def test_forged_header_and_query_param_ignored(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        tenant_b: Tenant,
        owner_user_a: User,
    ):
        """Passing X-Tenant-ID header or ?tenant_id= pointing to Tenant B has zero effect."""
        set_tenant(db_session, tenant_b.id)
        now = datetime.now(timezone.utc)
        ret_b = Retailer(id=uuid.uuid4(), tenant_id=tenant_b.id, name="Secret Retailer B", created_at=now)
        db_session.add(ret_b)
        db_session.flush()

        inv_b = Invoice(
            id=uuid.uuid4(),
            tenant_id=tenant_b.id,
            retailer_id=ret_b.id,
            invoice_number="INV-SECRET-B-999",
            amount_santim=999900,
            issued_date=now.date(),
            due_date=now.date() + timedelta(days=30),
            created_at=now,
            created_by=owner_user_a.id,
        )
        db_session.add(inv_b)
        db_session.commit()

        set_tenant(db_session, tenant_a.id)
        authenticate_client(client, db_session, owner_user_a)

        # Attempt to access dashboard with Tenant B header and query param
        resp = client.get(f"/?tenant_id={tenant_b.id}", headers={"X-Tenant-ID": str(tenant_b.id)})
        assert resp.status_code == 200
        # Must not contain Tenant B data
        assert "INV-SECRET-B-999" not in resp.text
        assert "Secret Retailer B" not in resp.text
        assert tenant_a.name in resp.text

    def test_sale_creation_cannot_inject_foreign_tenant(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        tenant_b: Tenant,
        owner_user_a: User,
    ):
        """Submitting tenant_id=Tenant B in form payload does not cross tenants."""
        now = datetime.now(timezone.utc)
        ret_a = Retailer(id=uuid.uuid4(), tenant_id=tenant_a.id, name="Retailer A", created_at=now)
        db_session.add(ret_a)
        db_session.flush()

        authenticate_client(client, db_session, owner_user_a)

        data = {
            "invoice_number": "INV-SPOOF-TEST",
            "retailer_id": str(ret_a.id),
            "amount_etb": "5000.00",
            "due_date": "2026-12-31",
            "tenant_id": str(tenant_b.id),  # Attempted injection
        }
        resp = client.post("/sales", data=data, follow_redirects=False)
        assert resp.status_code == 303

        # Invariant: Invoice must strictly be created under tenant_a
        inv = db_session.execute(
            select(Invoice).where(Invoice.invoice_number == "INV-SPOOF-TEST")
        ).scalar_one()
        assert inv.tenant_id == tenant_a.id
        assert inv.tenant_id != tenant_b.id


# ---------------------------------------------------------------------------
# 2. Cashier Role Restrictions
# ---------------------------------------------------------------------------
class TestCashierRoleRestrictions:
    def test_cashier_blocked_from_all_owner_only_routes(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        cashier_user_a: User,
    ):
        """Cashier must receive HTTP 403 on every owner-only web endpoint."""
        authenticate_client(client, db_session, cashier_user_a)
        dummy_id = uuid.uuid4()

        # 1. Statement upload
        files = {"file": ("test.csv", b"dummy,csv", "text/csv")}
        resp = client.post("/statements/upload", data={"source_name": "cbe_csv"}, files=files)
        assert resp.status_code == 403, "Cashier should not upload statements"

        # 2. Match approval
        resp = client.post(f"/matches/{dummy_id}/approve")
        assert resp.status_code == 403, "Cashier should not approve matches"

        # 3. Mark unverified (L4 override)
        resp = client.post(f"/matches/{dummy_id}/mark-unverified")
        assert resp.status_code == 403, "Cashier should not mark unverified"

        # 4. Match rejection
        resp = client.post(f"/matches/{dummy_id}/reject")
        assert resp.status_code == 403, "Cashier should not reject matches"

        # 5. Full sales CSV export
        resp = client.get("/exports/sales.csv")
        assert resp.status_code == 403, "Cashier should not download sales export"

        # 6. Full payments CSV export
        resp = client.get("/exports/payments.csv")
        assert resp.status_code == 403, "Cashier should not download payments export"

        # 7. Accountant CSV export
        resp = client.get("/exports/accountant.csv")
        assert resp.status_code == 403, "Cashier should not download accountant export"

        # 8. User management listing
        resp = client.get("/settings/users")
        assert resp.status_code == 403, "Cashier should not list users"

        # 9. Provision user
        user_data = {
            "display_name": "Sub User",
            "role": "cashier",
            "password": "ValidPassword123!",
            "email": "test@alpha.et",
        }
        resp = client.post("/settings/users", data=user_data)
        assert resp.status_code == 403, "Cashier should not create users"

        # 10. Reset password
        resp = client.post(f"/settings/users/{dummy_id}/reset-password", data={"new_password": "NewValidPassword123!"})
        assert resp.status_code == 403, "Cashier should not reset passwords"

        # 11. Deactivate user
        resp = client.post(f"/settings/users/{dummy_id}/deactivate")
        assert resp.status_code == 403, "Cashier should not deactivate users"

        # 12. Stage 1: Void invoice
        resp = client.post(f"/invoices/{dummy_id}/void", data={"reason_code": "CUSTOMER_CANCELED"})
        assert resp.status_code == 403, "Cashier should not void invoices"

        # 13. Stage 2: Rematch match
        resp = client.post(f"/matches/{dummy_id}/rematch", data={"target_invoice_id": str(dummy_id)})
        assert resp.status_code == 403, "Cashier should not rematch matches"

        # 14. Stage 2: Rematch payment
        resp = client.post(f"/payments/{dummy_id}/rematch", data={"target_invoice_id": str(dummy_id)})
        assert resp.status_code == 403, "Cashier should not rematch payments"

        # 15. Stage 3: Statement wizard upload
        resp = client.post("/statements/wizard/upload", files={"file": ("test.csv", b"dummy,csv", "text/csv")})
        assert resp.status_code == 403, "Cashier should not upload statement via wizard"

        # 16. Stage 3: Statement wizard preview
        resp = client.post(
            "/statements/wizard/preview",
            data={
                "cache_token": "fake",
                "filename": "f.csv",
                "date_column": "Date",
                "date_format": "%Y-%m-%d",
                "amount_column": "Amt",
            },
        )
        assert resp.status_code == 403, "Cashier should not preview statement wizard"

        # 17. Stage 3: Statement wizard confirm
        resp = client.post(
            "/statements/wizard/confirm",
            data={
                "cache_token": "fake",
                "filename": "f.csv",
                "date_column": "Date",
                "date_format": "%Y-%m-%d",
                "amount_column": "Amt",
            },
        )
        assert resp.status_code == 403, "Cashier should not confirm statement wizard"

        # 18. Stage 4: Reminder log
        resp = client.post(f"/reminders/{dummy_id}/log", data={"channel": "sms"})
        assert resp.status_code == 403, "Cashier should not log reminders"

        # 19. Stage 4: Reminder promise
        resp = client.post(
            f"/reminders/{dummy_id}/promise",
            data={"amount_etb": "100.00", "promised_date": "2026-12-01"},
        )
        assert resp.status_code == 403, "Cashier should not record promises"

        # 20. Stage 4: Cancel promise
        resp = client.post(f"/promises/{dummy_id}/cancel")
        assert resp.status_code == 403, "Cashier should not cancel promises"

    @pytest.mark.asyncio
    async def test_telegram_cashier_blocked_from_owner_actions(
        self,
        db_session: Session,
        tenant_a: Tenant,
        cashier_user_a: User,
        monkeypatch,
    ):
        """Telegram cashier role cannot trigger match approval or review queue."""
        from contextlib import contextmanager
        from unittest.mock import AsyncMock, MagicMock

        @contextmanager
        def _test_session_scope():
            yield db_session

        monkeypatch.setattr("app.channels.telegram.bot.get_session_scope", _test_session_scope)

        # 1. Callback query mock for approve
        callback_query = MagicMock()
        callback_query.data = f"approve:{uuid.uuid4()}"
        callback_query.from_user.id = 777888
        callback_query.answer = AsyncMock()
        cashier_user_a.telegram_id = 777888
        db_session.flush()

        await handle_approve_callback(callback_query)
        callback_query.answer.assert_called_with("Only owners can approve payment matches.", show_alert=True)

        # 2. Callback query mock for mark_unverified
        callback_query_unv = MagicMock()
        callback_query_unv.data = f"unverified:{uuid.uuid4()}"
        callback_query_unv.from_user.id = 777888
        callback_query_unv.answer = AsyncMock()

        await handle_unverified_callback(callback_query_unv)
        callback_query_unv.answer.assert_called_with("✕ Permission denied: Only owners can mark L4 items as accepted_unverified.", show_alert=True)

        # 3. Message mock for /review
        message = MagicMock()
        message.from_user.id = 777888
        message.answer = AsyncMock()

        await handle_review(message)
        message.answer.assert_called_with("Only owners can review proposed matches.")


# ---------------------------------------------------------------------------
# 3. Automated Route Sweep for Unauthenticated Protection
# ---------------------------------------------------------------------------
class TestAutomatedRouteAuthSweep:
    PUBLIC_PATHS = {
        "/health": {"GET"},
        "/login": {"GET", "POST"},
        "/confirm-balance/{raw_token}": {"GET"},
        "/confirm-balance/{raw_token}/confirm": {"POST"},
        "/confirm-balance/{raw_token}/dispute": {"POST"},
    }

    def test_all_non_public_routes_strictly_reject_unauthenticated_requests(
        self,
        client: TestClient,
    ):
        """
        Dynamically iterates through every route registered in FastAPI.
        Asserts that any route not in PUBLIC_PATHS returns HTTP 401 Unauthorized when unauthenticated.
        """
        unprotected_routes = []

        for route in app.routes:
            if not isinstance(route, APIRoute):
                continue

            path = route.path
            for method in route.methods:
                if method in ("HEAD", "OPTIONS"):
                    continue

                if path in self.PUBLIC_PATHS and method in self.PUBLIC_PATHS[path]:
                    continue

                # Prepare test path by replacing path params like {match_id} with dummy UUID
                test_path = path.replace("{match_id}", str(uuid.uuid4()))
                test_path = test_path.replace("{user_id}", str(uuid.uuid4()))
                test_path = test_path.replace("{retailer_id}", str(uuid.uuid4()))

                # Ensure client has no cookies or auth headers
                client.cookies.clear()
                client.headers.clear()

                if method == "GET":
                    resp = client.get(test_path)
                elif method == "POST":
                    resp = client.post(test_path, data={})
                elif method == "DELETE":
                    resp = client.delete(test_path)
                else:
                    continue

                if resp.status_code != 401:
                    unprotected_routes.append(f"{method} {path} -> HTTP {resp.status_code}")

        assert len(unprotected_routes) == 0, f"Unauthenticated routes failed to return 401: {unprotected_routes}"


# ---------------------------------------------------------------------------
# 4. CSRF Synchronizer Token Protection
# ---------------------------------------------------------------------------
class TestCsrfProtection:
    def test_state_changing_post_requires_csrf_token(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """POST without CSRF token returns HTTP 403 Forbidden."""
        session_rec, raw_token = create_user_session(db_session, user=owner_user_a)
        db_session.commit()

        client.cookies.set(SESSION_COOKIE_NAME, raw_token)
        # Clear headers to ensure no CSRF token present
        client.headers.pop("x-csrf-token", None)

        # Missing CSRF
        resp = client.post("/sales", data={"invoice_number": "INV-CSRF-1"})
        assert resp.status_code == 403
        assert "Invalid or missing CSRF token" in resp.json()["detail"]

        # Invalid CSRF
        client.headers["x-csrf-token"] = "invalid_csrf_token_hash"
        resp = client.post("/sales", data={"invoice_number": "INV-CSRF-1"})
        assert resp.status_code == 403
        assert "Invalid or missing CSRF token" in resp.json()["detail"]

        # Valid CSRF header
        valid_csrf = generate_csrf_token(session_rec.id, settings.secret_key)
        client.headers["x-csrf-token"] = valid_csrf
        # Now CSRF passes (route proceeds to parameter validation / logic)
        resp = client.post("/sales", data={})
        assert resp.status_code != 403

    def test_all_stages_1_to_5_post_routes_require_csrf(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """All POST routes added across Stages 1-5 must return HTTP 403 when CSRF is missing."""
        session_rec, raw_token = create_user_session(db_session, user=owner_user_a)
        db_session.commit()

        client.cookies.set(SESSION_COOKIE_NAME, raw_token)
        client.headers.pop("x-csrf-token", None)
        dummy_id = uuid.uuid4()

        stage_post_endpoints = [
            (f"/invoices/{dummy_id}/void", {"data": {"reason_code": "CUSTOMER_CANCELED"}}),
            (f"/matches/{dummy_id}/rematch", {"data": {"target_invoice_id": str(dummy_id)}}),
            (f"/payments/{dummy_id}/rematch", {"data": {"target_invoice_id": str(dummy_id)}}),
            ("/statements/wizard/upload", {"files": {"file": ("test.csv", b"dummy,csv", "text/csv")}}),
            (
                "/statements/wizard/preview",
                {
                    "data": {
                        "cache_token": "fake",
                        "filename": "f.csv",
                        "date_column": "Date",
                        "date_format": "%Y-%m-%d",
                        "amount_column": "Amt",
                    }
                },
            ),
            (
                "/statements/wizard/confirm",
                {
                    "data": {
                        "cache_token": "fake",
                        "filename": "f.csv",
                        "date_column": "Date",
                        "date_format": "%Y-%m-%d",
                        "amount_column": "Amt",
                    }
                },
            ),
            (f"/reminders/{dummy_id}/log", {"data": {"channel": "sms"}}),
            (f"/reminders/{dummy_id}/promise", {"data": {"amount_etb": "100.00", "promised_date": "2026-12-01"}}),
            (f"/promises/{dummy_id}/cancel", {"data": {}}),
        ]

        for path, kwargs in stage_post_endpoints:
            resp = client.post(path, **kwargs)
            assert resp.status_code == 403, f"Route {path} did not reject missing CSRF token (got {resp.status_code})"
            assert "Invalid or missing CSRF token" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 5. Session Expiry, Logout, and Token Reuse
# ---------------------------------------------------------------------------
class TestSessionLifecycle:
    def test_logout_revokes_token(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """Logging out deletes the session from PostgreSQL and subsequent calls fail."""
        raw_token, csrf_token = authenticate_client(client, db_session, owner_user_a)
        db_session.commit()

        # Dashboard works before logout
        assert client.get("/").status_code == 200

        # Perform logout
        resp = client.post("/logout", follow_redirects=False)
        assert resp.status_code == 303
        assert "/login" in resp.headers["location"]

        # Subsequent call with previous token fails with 401
        client.cookies.set(SESSION_COOKIE_NAME, raw_token)
        resp_after = client.get("/")
        assert resp_after.status_code == 401

    def test_logout_all_revokes_all_user_sessions(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """Logout-all terminates all sessions across all devices for that user."""
        _, tok1 = create_user_session(db_session, user=owner_user_a)
        session_rec2, tok2 = create_user_session(db_session, user=owner_user_a)
        csrf2 = generate_csrf_token(session_rec2.id, settings.secret_key)
        db_session.commit()

        client.cookies.set(SESSION_COOKIE_NAME, tok2)
        client.headers["x-csrf-token"] = csrf2

        resp = client.post("/logout-all", follow_redirects=False)
        assert resp.status_code == 303

        # Both tokens must now be revoked
        client.cookies.set(SESSION_COOKIE_NAME, tok1)
        assert client.get("/").status_code == 401

        client.cookies.set(SESSION_COOKIE_NAME, tok2)
        assert client.get("/").status_code == 401

    def test_idle_timeout_expiration(
        self,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """Session inactive longer than idle timeout is expired and removed."""
        session_rec, raw_token = create_user_session(db_session, user=owner_user_a)
        now = datetime.now(timezone.utc)
        # Move last_activity_at back by 65 minutes (default timeout: 60)
        session_rec.last_activity_at = now - timedelta(minutes=65)
        db_session.flush()

        with pytest.raises(Exception) as exc:
            validate_session_token(db_session, raw_token=raw_token, idle_timeout_minutes=60)
        assert "timed out due to inactivity" in str(exc.value)

    def test_absolute_lifetime_expiration(
        self,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """Session exceeding absolute lifetime is expired and removed."""
        session_rec, raw_token = create_user_session(db_session, user=owner_user_a, lifetime_hours=12)
        now = datetime.now(timezone.utc)
        # Move expires_at back into the past
        session_rec.expires_at = now - timedelta(minutes=5)
        db_session.flush()

        with pytest.raises(Exception) as exc:
            validate_session_token(db_session, raw_token=raw_token)
        assert "Session has expired" in str(exc.value)


# ---------------------------------------------------------------------------
# 6. Persistent Rate Limiting & Account Lockout in PostgreSQL
# ---------------------------------------------------------------------------
class TestPersistentRateLimitingAndLockout:
    def test_consecutive_failed_logins_trigger_account_lockout(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
    ):
        """5 failed login attempts lock account for 15 minutes; persists across sessions."""
        owner_user_a.password_hash = hash_password("CorrectPassword123!")
        owner_user_a.failed_login_attempts = 0
        owner_user_a.locked_until = None
        db_session.commit()

        # Submit 5 failed attempts
        for _ in range(5):
            resp = client.post(
                "/login",
                data={"identifier": owner_user_a.email, "password": "WrongPassword999!"},
            )
            assert resp.status_code == 401
            assert "Invalid identifier or password" in resp.text

        db_session.expire_all()
        refreshed_user = db_session.get(User, owner_user_a.id)
        assert refreshed_user.failed_login_attempts >= 5
        assert refreshed_user.locked_until is not None
        assert refreshed_user.locked_until > datetime.now(timezone.utc)

        # 6th attempt with CORRECT password still rejected due to lockout (identical 401 per SEC-12)
        resp_locked = client.post(
            "/login",
            data={"identifier": owner_user_a.email, "password": "CorrectPassword123!"},
        )
        assert resp_locked.status_code == 401
        assert "Invalid identifier or password" in resp_locked.text

    def test_attacker_on_different_ip_cannot_lockout_legitimate_owner(
        self,
        client: TestClient,
        db_session: Session,
        owner_user_a: User,
    ):
        """
        SEC-05 Reconciliation:
        Attacker at 203.0.113.99 attempts repeated brute-force guessing against the owner.
        Attacker's IP is locked out, but the legitimate owner connecting from 192.168.1.50
        can authenticate successfully via both API (/api/v1/auth/login) and Web (/login).
        """
        owner_user_a.password_hash = hash_password("LegitOwnerPass123!")
        owner_user_a.failed_login_attempts = 0
        owner_user_a.locked_until = None
        db_session.commit()

        attacker_ip = "203.0.113.99"
        owner_ip = "192.168.1.50"

        # 1. Attacker performs 5 failed login attempts from attacker_ip
        for _ in range(5):
            res_att = client.post(
                "/api/v1/auth/login",
                json={"identifier": owner_user_a.email, "password": "AttackerBadPassword!"},
                headers={"X-Forwarded-For": attacker_ip},
            )
            assert res_att.status_code == 401

        # 2. Attacker is now locked out: even with the CORRECT password, attacker is rejected with 403
        res_att_locked = client.post(
            "/api/v1/auth/login",
            json={"identifier": owner_user_a.email, "password": "LegitOwnerPass123!"},
            headers={"X-Forwarded-For": attacker_ip},
        )
        assert res_att_locked.status_code in (401, 403)
        assert "locked" in res_att_locked.text.lower() or res_att_locked.status_code == 403

        # 3. Legitimate owner connecting from owner_ip with correct password can authenticate successfully via API
        res_owner_api = client.post(
            "/api/v1/auth/login",
            json={"identifier": owner_user_a.email, "password": "LegitOwnerPass123!"},
            headers={"X-Forwarded-For": owner_ip},
        )
        assert res_owner_api.status_code == 200
        assert "token" in res_owner_api.json()
        assert res_owner_api.json()["ok"] is True

        # 4. Legitimate owner connecting from owner_ip can also authenticate via Web UI
        res_owner_web = client.post(
            "/login",
            data={"identifier": owner_user_a.email, "password": "LegitOwnerPass123!"},
            headers={"X-Forwarded-For": owner_ip},
            follow_redirects=False,
        )
        assert res_owner_web.status_code == 303
        assert "session=" in res_owner_web.headers.get("set-cookie", "")

    def test_attacker_ip_failed_logins_never_activate_global_user_lockout(
        self,
        client: TestClient,
        db_session: Session,
        owner_user_a: User,
    ):
        """
        Prove that failed logins from an attacker IP:
        1. Only populate login:account_ip:{user_id}:{attacker_ip}.
        2. NEVER write or activate lockout:user:{user_id}.
        3. Never lock out legitimate requests from other IP addresses.
        4. Global lockout:user:{user_id} is activated strictly via explicit admin/quarantine action.
        """
        owner_user_a.password_hash = hash_password("SecretOwnerPass123!")
        owner_user_a.failed_login_attempts = 0
        owner_user_a.locked_until = None
        db_session.commit()

        attacker_ip = "198.51.100.222"
        legit_ip = "192.168.1.88"

        # Attacker submits 15 failed logins
        for _ in range(15):
            client.post(
                "/api/v1/auth/login",
                json={"identifier": owner_user_a.email, "password": "BadPassword123!"},
                headers={"X-Forwarded-For": attacker_ip},
            )

        db_session.expire_all()

        # 1. Assert lockout:user:{id} is NOT activated in the database
        global_bucket = db_session.get(RateLimitBucket, f"lockout:user:{owner_user_a.id}")
        assert global_bucket is None, "Failed logins from attacker IP improperly created global user lockout bucket!"

        # 2. Assert attacker IP bucket is locked
        attacker_bucket = db_session.get(RateLimitBucket, f"login:account_ip:{owner_user_a.id}:{attacker_ip}")
        assert attacker_bucket is not None
        assert attacker_bucket.locked_until is not None
        assert attacker_bucket.locked_until > datetime.now(timezone.utc)

        # 3. Assert is_account_locked_for_request is False for legitimate IP
        assert not is_account_locked_for_request(
            db_session,
            user_id=owner_user_a.id,
            client_ip=legit_ip,
            user_locked_until=owner_user_a.locked_until,
            failed_login_attempts=owner_user_a.failed_login_attempts,
        )

        # 4. Legitimate owner on legit_ip authenticates with HTTP 200
        res_legit = client.post(
            "/api/v1/auth/login",
            json={"identifier": owner_user_a.email, "password": "SecretOwnerPass123!"},
            headers={"X-Forwarded-For": legit_ip},
        )
        assert res_legit.status_code == 200
        assert res_legit.json()["ok"] is True

        # 5. Only explicit lock_user_globally activates lockout:user:{id} and locks all IPs
        lock_user_globally(db_session, user_id=owner_user_a.id, duration_minutes=30)
        db_session.commit()

        global_bucket_after = db_session.get(RateLimitBucket, f"lockout:user:{owner_user_a.id}")
        assert global_bucket_after is not None
        assert global_bucket_after.locked_until is not None

        # Now legitimate IP is also locked because of explicit global lockout
        assert is_account_locked_for_request(
            db_session,
            user_id=owner_user_a.id,
            client_ip=legit_ip,
            user_locked_until=owner_user_a.locked_until,
            failed_login_attempts=owner_user_a.failed_login_attempts,
        )

    def test_rate_limit_bucket_stored_in_postgres(
        self,
        db_session: Session,
    ):
        """Rate limit counters persist in PostgreSQL rate_limit_buckets table."""
        key = f"test:ip:{uuid.uuid4()}"
        check_persistent_rate_limit(db_session, key=key, max_requests=2, window_seconds=60)
        check_persistent_rate_limit(db_session, key=key, max_requests=2, window_seconds=60)
        db_session.commit()

        bucket = db_session.get(RateLimitBucket, key)
        assert bucket is not None
        assert bucket.attempts == 2

        # 3rd request should raise RateLimitExceededError
        with pytest.raises(Exception):
            check_persistent_rate_limit(db_session, key=key, max_requests=2, window_seconds=60)

    def test_spoofed_forwarded_for_header_from_untrusted_client_is_ignored(
        self,
        db_session: Session,
        owner_user_a: User,
    ):
        """
        SEC-05: Trust X-Forwarded-For and X-Real-IP ONLY from configured reverse proxy.
        If an untrusted client connects directly and sends spoofed headers, the socket IP
        must be used and the spoofed header must be strictly ignored.
        """
        # 1. Untrusted peer sending spoofed X-Forwarded-For and X-Real-IP
        class UntrustedPeerRequest:
            client = type("Client", (), {"host": "203.0.113.195"})()
            headers = {
                "x-forwarded-for": "10.0.0.1, 10.0.0.2",
                "x-real-ip": "10.0.0.1",
            }

        client_ip = _get_client_ip(UntrustedPeerRequest())
        assert client_ip == "203.0.113.195", f"Expected socket IP 203.0.113.195, got {client_ip}"

        # 2. Trusted reverse proxy peer (127.0.0.1)
        class TrustedPeerRequest:
            client = type("Client", (), {"host": "127.0.0.1"})()
            headers = {
                "x-forwarded-for": "198.51.100.10, 203.0.113.50",
            }

        trusted_ip = _get_client_ip(TrustedPeerRequest())
        # The rightmost IP in the chain (appended by trusted proxy) is trusted
        assert trusted_ip == "203.0.113.50"

        # 3. Trusted reverse proxy peer with X-Real-IP set by Nginx
        class TrustedPeerWithRealIp:
            client = type("Client", (), {"host": "127.0.0.1"})()
            headers = {
                "x-real-ip": "203.0.113.77",
                "x-forwarded-for": "1.2.3.4, 203.0.113.77",
            }

        trusted_real_ip = _get_client_ip(TrustedPeerWithRealIp())
        assert trusted_real_ip == "203.0.113.77"

    def test_distributed_failed_logins_emit_owner_alert_and_apply_soft_throttle(
        self,
        client: TestClient,
        db_session: Session,
        owner_user_a: User,
    ):
        """
        SEC-05 & Distributed Brute-Force Defense:
        When an attacker distributes failed attempts across 10 distinct IPs:
        1. No individual IP is locked (<5 attempts per IP).
        2. user.failed_login_attempts accumulates to 10.
        3. Audit events `auth.distributed_failed_logins_alert` are emitted at thresholds 5 and 10.
        4. Soft progressive tarpit throttle is computed (0.5s for 10 attempts).
        5. Legitimate owner from 192.168.1.1 logs in with CORRECT password:
           - Authentication succeeds immediately with HTTP 200.
           - user.failed_login_attempts is reset to 0.
           - user.locked_until remains None (ZERO lockout abuse).
        """
        owner_user_a.password_hash = hash_password("CorrectOwnerPass123!")
        owner_user_a.failed_login_attempts = 0
        owner_user_a.locked_until = None
        db_session.commit()

        # Attacker uses 10 distinct IPs, 1 attempt each
        for i in range(10):
            ip = f"203.0.113.{10 + i}"
            res = client.post(
                "/api/v1/auth/login",
                json={"identifier": owner_user_a.email, "password": "BadPassword123!"},
                headers={"X-Forwarded-For": ip},
            )
            assert res.status_code == 401

        db_session.expire_all()
        user_after = db_session.get(User, owner_user_a.id)
        assert user_after.failed_login_attempts == 10

        # Check audit alerts were recorded in events table
        alerts = db_session.execute(
            select(Event).where(
                Event.event_type == "auth.distributed_failed_logins_alert",
                Event.aggregate_id == owner_user_a.id,
            )
        ).scalars().all()
        assert len(alerts) >= 2, f"Expected at least 2 distributed alerts (at 5 and 10), got {len(alerts)}"
        assert alerts[0].payload["failed_login_attempts"] == 5
        assert alerts[1].payload["failed_login_attempts"] == 10

        # Check soft throttle calculation
        delay = check_user_soft_throttle(db_session, failed_login_attempts=user_after.failed_login_attempts)
        assert delay == 0.5

        # Owner connects from clean IP with correct password -> succeeds without lockout
        legit_ip = "192.168.1.1"
        res_owner = client.post(
            "/api/v1/auth/login",
            json={"identifier": owner_user_a.email, "password": "CorrectOwnerPass123!"},
            headers={"X-Forwarded-For": legit_ip},
        )
        assert res_owner.status_code == 200
        assert res_owner.json()["ok"] is True

        db_session.expire_all()
        user_clean = db_session.get(User, owner_user_a.id)
        assert user_clean.failed_login_attempts == 0
        assert user_clean.locked_until is None
        assert check_user_soft_throttle(db_session, failed_login_attempts=0) == 0.0

    def test_password_rules_enforcement(self):
        """
        Verify password complexity and entropy rules:
        - Minimum length 10 characters.
        - Non-empty and not purely whitespace.
        - Not entirely numeric.
        - Not in common trivial blacklist.
        """
        # Weak passwords that must be rejected
        weak_passwords = [
            "short",
            "123456789",
            "          ",
            "123456789012",
            "password123",
            "admin12345",
            "qwertyuiop",
        ]
        for pwd in weak_passwords:
            with pytest.raises(ValueError):
                validate_password_rules(pwd)
            with pytest.raises(ValueError):
                hash_password(pwd)

        # Valid strong passwords
        strong_passwords = [
            "CorrectPassword123!",
            "SecurePassphrase2026",
            "birana-telecom-2026",
        ]
        for pwd in strong_passwords:
            validate_password_rules(pwd)
            h = hash_password(pwd)
            assert h.startswith("$argon2id$")


# ---------------------------------------------------------------------------
# 7. Cross-Tenant Data Isolation Under Authenticated Sessions
# ---------------------------------------------------------------------------
class TestCrossTenantDataIsolation:
    def test_tenant_a_cannot_access_tenant_b_resources(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        tenant_b: Tenant,
        owner_user_a: User,
        owner_user_b: User,
    ):
        """User in Tenant A guessing UUIDs of Tenant B receives HTTP 404."""
        now = datetime.now(timezone.utc)
        ret_b = Retailer(id=uuid.uuid4(), tenant_id=tenant_b.id, name="Retailer B", created_at=now)
        inv_b = Invoice(
            id=uuid.uuid4(),
            tenant_id=tenant_b.id,
            retailer_id=ret_b.id,
            invoice_number="INV-B-ISOLATION",
            amount_santim=200000,
            issued_date=now.date(),
            due_date=now.date() + timedelta(days=30),
            created_at=now,
            created_by=owner_user_b.id,
        )
        batch_b = ImportBatch(
            id=uuid.uuid4(),
            tenant_id=tenant_b.id,
            source_type="bank_statement",
            evidence_level=EvidenceLevel.L2.value,
            imported_by=owner_user_b.id,
            imported_at=now,
        )
        pl_b = PaymentLine(
            id=uuid.uuid4(),
            tenant_id=tenant_b.id,
            import_batch_id=batch_b.id,
            value_date=now.date(),
            amount_santim=200000,
            evidence_level=EvidenceLevel.L2.value,
            state="proposed",
            created_at=now,
        )
        pm_b = PaymentMatch(
            id=uuid.uuid4(),
            tenant_id=tenant_b.id,
            invoice_id=inv_b.id,
            payment_line_id=pl_b.id,
            matched_santim=200000,
            tier="tier_a",
            state="proposed",
            created_at=now,
        )
        db_session.add_all([ret_b, inv_b, batch_b, pl_b, pm_b])
        db_session.commit()

        authenticate_client(client, db_session, owner_user_a)

        # 1. Attempt to approve Tenant B match
        resp = client.post(f"/matches/{pm_b.id}/approve")
        assert resp.status_code == 404, "Cross-tenant match must return 404"

        # 2. Attempt to reset Tenant B owner's password
        resp = client.post(f"/settings/users/{owner_user_b.id}/reset-password", data={"new_password": "HackedPassword123!"})
        assert resp.status_code == 404, "Cross-tenant user must return 404"

        # 3. Attempt to deactivate Tenant B owner
        resp = client.post(f"/settings/users/{owner_user_b.id}/deactivate")
        assert resp.status_code == 404, "Cross-tenant user must return 404"


# ---------------------------------------------------------------------------
# 8. Deactivated User Immediate Revocation
# ---------------------------------------------------------------------------
class TestDeactivatedUserRevocation:
    def test_deactivating_user_immediately_invalidates_active_sessions(
        self,
        client: TestClient,
        db_session: Session,
        tenant_a: Tenant,
        owner_user_a: User,
        cashier_user_a: User,
    ):
        """When an owner deactivates a cashier, cashier's session stops working immediately."""
        session_rec, cashier_raw_token = create_user_session(db_session, user=cashier_user_a)
        db_session.commit()

        # Cashier session initially works
        client.cookies.set(SESSION_COOKIE_NAME, cashier_raw_token)
        assert client.get("/").status_code == 200

        # Owner deactivates the cashier
        authenticate_client(client, db_session, owner_user_a)
        resp = client.post(f"/settings/users/{cashier_user_a.id}/deactivate", follow_redirects=False)
        assert resp.status_code == 303

        # Verify DB state
        db_session.expire_all()
        refreshed_cashier = db_session.get(User, cashier_user_a.id)
        assert refreshed_cashier.is_active is False

        # Cashier's active session is terminated
        client.cookies.set(SESSION_COOKIE_NAME, cashier_raw_token)
        resp_after = client.get("/")
        assert resp_after.status_code == 401
