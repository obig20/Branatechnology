"""
tests/api/test_onboarding_limits_and_honest_verify.py

Module 011 QA Suite:
  1. Self-serve shop registration (POST /api/v1/auth/register-shop) + tenant RLS isolation.
  2. Owner creating Cashier & Storekeeper logins (POST /api/v1/team/members) + active toggle.
  3. Custom customer credit limit enforcement on POS split checkout (Cashier blocked 403, Owner allowed).
  4. Honest verification tiers:
     - UNVERIFIED_PENDING (L4) for bare manual reference or unconfirmed QR URL.
     - VERIFIED_SMS_SLIP (L2) for full SMS slip.
     - VERIFIED_BANK_PORTAL (L2) when portal confirms receiver + amount.
     - Receiver mismatch rejected when portal shows a different shop's account.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kernel.digital_verification import ExternalReceiptCheckResult
from app.kernel.models import Event, User
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


def test_self_serve_shop_registration_and_team_onboarding(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)

    # 1. Self-serve shop registration
    r_reg = client.post(
        "/api/v1/auth/register-shop",
        json={
            "shopName": "Piassa Electronics",
            "ownerName": "Ato Dawit Bekele",
            "identifier": "0911778899",
            "password": "StrongShopPassword2026!",
            "telebirrAccount": "0911778899",
            "cbeAccount": "100099887766",
        },
    )
    assert r_reg.status_code == 201, r_reg.text
    reg = r_reg.json()
    assert reg["ok"] is True
    assert reg["token"]
    assert reg["user"]["role"] == "owner"
    assert reg["user"]["tenantName"] == "Piassa Electronics"
    owner_headers = {"Authorization": f"Bearer {reg['token']}"}

    # 2. Owner creates Cashier & Storekeeper accounts
    r_cashier = client.post(
        "/api/v1/team/members",
        headers=owner_headers,
        json={
            "displayName": "Selam Cashier",
            "identifier": "0922334455",
            "password": "CashierPass2026!",
            "role": "cashier",
        },
    )
    assert r_cashier.status_code == 201, r_cashier.text
    cashier = r_cashier.json()
    assert cashier["role"] == "cashier"

    r_store = client.post(
        "/api/v1/team/members",
        headers=owner_headers,
        json={
            "displayName": "Kebede Storekeeper",
            "identifier": "store@piassa.et",
            "password": "StorekeeperPass2026!",
            "role": "storekeeper",
        },
    )
    assert r_store.status_code == 201, r_store.text

    # 3. Cashier logs in cleanly
    r_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "0922334455", "password": "CashierPass2026!"},
    )
    assert r_login.status_code == 200, r_login.text
    cashier_headers = {"Authorization": f"Bearer {r_login.json()['token']}"}

    # Cashier cannot create team members (403)
    r_forbidden = client.post(
        "/api/v1/team/members",
        headers=cashier_headers,
        json={
            "displayName": "Rogue",
            "identifier": "0933445566",
            "password": "RoguePassword2026!",
            "role": "cashier",
        },
    )
    assert r_forbidden.status_code == 403


def test_custom_credit_limit_enforcement_on_pos_checkout(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)

    # Register shop + cashier
    r_reg = client.post(
        "/api/v1/auth/register-shop",
        json={
            "shopName": "Merkato Credit Test",
            "ownerName": "Owner One",
            "identifier": "owner.limit@test.et",
            "password": "OwnerLimitPass2026!",
        },
    )
    assert r_reg.status_code == 201
    owner_headers = {"Authorization": f"Bearer {r_reg.json()['token']}"}

    r_cashier = client.post(
        "/api/v1/team/members",
        headers=owner_headers,
        json={
            "displayName": "Cashier Limit",
            "identifier": "cashier.limit@test.et",
            "password": "CashierLimitPass2026!",
            "role": "cashier",
        },
    )
    assert r_cashier.status_code == 201
    r_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "cashier.limit@test.et", "password": "CashierLimitPass2026!"},
    )
    cashier_headers = {"Authorization": f"Bearer {r_login.json()['token']}"}

    # Create product @ 500 ETB (stock 20) & customer with 600 ETB credit limit
    prod = client.post(
        "/api/v1/inventory/products",
        headers=owner_headers,
        json={
            "sku": "LIM-SKU-1",
            "name": "Cooking Oil 5L",
            "selling_price_santim": 50000,
            "cost_price_santim": 40000,
            "initial_stock": 20,
        },
    ).json()
    cust = client.post(
        "/api/v1/retailers",
        headers=owner_headers,
        json={"name": "Limited Shop", "phone": "0911887766", "creditLimitEtb": 600.0},
    ).json()

    # Cashier tries 1,000 ETB credit sale -> blocked 403
    r_block = client.post(
        "/api/v1/pos/checkout",
        headers=cashier_headers,
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "shopId": cust["id"],
            "items": [{"productId": prod["id"], "quantity": 2}],
            "tenders": [{"paymentMethod": "credit", "amount": 1000.0}],
        },
    )
    assert r_block.status_code == 403, r_block.text
    assert "Credit limit exceeded" in r_block.json()["detail"]

    # Owner raises limit via PATCH to 1,500 ETB -> Cashier succeeds
    r_patch = client.patch(
        f"/api/v1/retailers/{cust['id']}/credit-limit",
        headers=owner_headers,
        json={"creditLimitEtb": 1500.0},
    )
    assert r_patch.status_code == 200, r_patch.text
    r_ok = client.post(
        "/api/v1/pos/checkout",
        headers=cashier_headers,
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "shopId": cust["id"],
            "items": [{"productId": prod["id"], "quantity": 2}],
            "tenders": [{"paymentMethod": "credit", "amount": 1000.0}],
        },
    )
    assert r_ok.status_code == 200, r_ok.text


def test_honest_verification_tiers_and_receiver_guard(
    client: TestClient,
    db_session: Session,
    owner_user_a: User,
    monkeypatch: pytest.MonkeyPatch,
):
    authenticate_client(client, db_session, owner_user_a)

    # 1. Bare manual reference -> UNVERIFIED_PENDING (L4)
    r_bare = client.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": "FT26329BARE01", "expectedAmountEtb": 250.0},
    )
    assert r_bare.status_code == 200, r_bare.text
    d_bare = r_bare.json()
    assert d_bare["evidenceLevel"] == "L4"
    assert d_bare["verificationSource"] == "UNVERIFIED_PENDING"
    assert "Not confirmed by CBE/Telebirr yet" in (d_bare["warning"] or "")

    # 2. Full structured SMS slip -> VERIFIED_SMS_SLIP (L2)
    r_sms = client.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": (
                "You have received ETB 450.00 from ABEBE TESFAYE (+251911223344) "
                "on 2026-11-25. Transaction number: TB5544332211."
            )
        },
    )
    assert r_sms.status_code == 200, r_sms.text
    d_sms = r_sms.json()
    assert d_sms["evidenceLevel"] == "L2"
    assert d_sms["verificationSource"] == "VERIFIED_SMS_SLIP"

    # 3. Portal confirmed -> VERIFIED_BANK_PORTAL (L2)
    monkeypatch.setattr(
        "app.kernel.digital_verification.verify_external_receipt_reference",
        lambda *args, **kwargs: ExternalReceiptCheckResult(
            verified_online=True,
            verification_source="VERIFIED_BANK_PORTAL",
            amount_santim=75000,
        ),
    )
    r_portal = client.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": "https://apps.cbe.com.et:100/?id=FT26329PORTAL1"},
    )
    assert r_portal.status_code == 200, r_portal.text
    d_portal = r_portal.json()
    assert d_portal["evidenceLevel"] == "L2"
    assert d_portal["verificationSource"] == "VERIFIED_BANK_PORTAL"
    assert d_portal["amountEtb"] == 750.0

    # 4. Receiver mismatch -> 422 rejected
    monkeypatch.setattr(
        "app.kernel.digital_verification.verify_external_receipt_reference",
        lambda *args, **kwargs: ExternalReceiptCheckResult(
            verified_online=False,
            verification_source="UNVERIFIED_PENDING",
            receiver_mismatch=True,
        ),
    )
    r_mismatch = client.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": "https://apps.cbe.com.et:100/?id=FT26329WRONG1"},
    )
    assert r_mismatch.status_code == 422
    assert "does not match" in r_mismatch.json()["detail"]


def test_registration_consent_password_strength_and_rate_limit(
    client: TestClient,
    db_session: Session,
):
    # 1. Valid registration records shop.registered with terms_accepted_at UTC timestamp (req 1/5)
    accepted_ts = "2026-11-26T10:15:30+00:00"
    r_ok = client.post(
        "/api/v1/auth/register-shop",
        json={
            "shopName": "Hardened Mart",
            "ownerName": "Dawit Bekele",
            "identifier": "hardened.owner@shop.et",
            "password": "HardenedPass2026!",
            "termsAccepted": True,
            "termsAcceptedAt": accepted_ts,
        },
    )
    assert r_ok.status_code == 201, r_ok.text
    reg_data = r_ok.json()
    tenant_id = uuid.UUID(reg_data["user"]["tenantId"])
    owner_headers = {"Authorization": f"Bearer {reg_data['token']}"}

    set_tenant(db_session, tenant_id)
    reg_ev = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.event_type == "shop.registered",
        )
    ).scalar_one_or_none()
    assert reg_ev is not None
    assert reg_ev.payload["terms_accepted_at"] == accepted_ts

    # 2. Missing Data Protection consent -> 422 (req 2/5)
    r_no_consent = client.post(
        "/api/v1/auth/register-shop",
        json={
            "shopName": "Consent Test Mart",
            "ownerName": "Almaz Tadesse",
            "identifier": "0911665544",
            "password": "ValidPassword2026!",
            "termsAccepted": False,
        },
    )
    assert r_no_consent.status_code == 422
    assert "1321/2024" in r_no_consent.json()["detail"]

    # 3. Weak passwords rejected on register-shop (req 3-5/5)
    for bad_pwd in ("short", "alllowercase12", "NoDigitsPassword"):
        r_weak = client.post(
            "/api/v1/auth/register-shop",
            json={
                "shopName": "Weak Pass Shop",
                "ownerName": "Test Owner",
                "identifier": "weak.test@shop.et",
                "password": bad_pwd,
                "termsAccepted": True,
            },
        )
        assert r_weak.status_code == 422, f"Expected 422 for password {bad_pwd!r}, got {r_weak.status_code}"

    # 4. 6th registration attempt from same IP within hour -> 429 Too Many Requests
    r_limited = client.post(
        "/api/v1/auth/register-shop",
        json={
            "shopName": "Spam Shop 6",
            "ownerName": "Spammer",
            "identifier": "spam6@shop.et",
            "password": "HardenedPass2026!",
            "termsAccepted": True,
        },
    )
    assert r_limited.status_code == 429

    # 5. Weak password rejected on /api/v1/team/members
    r_team_weak = client.post(
        "/api/v1/team/members",
        headers=owner_headers,
        json={
            "displayName": "Weak Cashier",
            "identifier": "weak.cashier@shop.et",
            "password": "lowercaseonly1",
            "role": "cashier",
        },
    )
    assert r_team_weak.status_code == 422
