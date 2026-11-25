"""
tests/api/test_sms_sale_sync_api.py

Module 010 QA Suite:
  1. Telebirr / CBE SMS parsing via POST /api/v1/pos/sms-sale-preview.
  2. Exact-match single-SKU quantity suggestion math (qty * selling_price == amount_santim).
  3. Atomic POS checkout with L2 digital reference + automatic stock deduction + events.
  4. Duplicate SMS reference 409 Conflict replay protection.
  5. QR receipt verification compatibility & tenant RLS isolation.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kernel.models import Event, User
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


@pytest.fixture
def owner_client_a(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


def test_sms_sale_preview_to_l2_checkout_and_duplicate_block(
    owner_client_a: TestClient,
    db_session: Session,
    owner_user_a: User,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)

    # 1. Create product @ 120.00 ETB (12,000 santim) with initial_stock = 10
    r_prod = owner_client_a.post(
        "/api/v1/inventory/products",
        json={
            "sku": "SMS-COFFEE-250",
            "barcode": "600777888999",
            "name": "Coffee 250g",
            "selling_price_santim": 12000,
            "cost_price_santim": 8500,
            "initial_stock": 10,
        },
    )
    assert r_prod.status_code == 201, r_prod.text
    prod = r_prod.json()

    # 2. Preview Telebirr SMS for 600.00 ETB -> expects 5 x Coffee 250g = 600 ETB
    sms_text = (
        "Dear Customer, You have received ETB 600.00 from ABEBE KEBEDE (251911223344) "
        "on 2026-11-25. Transaction number: TB99112233."
    )
    r_prev = owner_client_a.post("/api/v1/pos/sms-sale-preview", json={"smsText": sms_text})
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["amountSantim"] == 60000
    assert prev["amountEtb"] == 600.0
    assert prev["method"] == "telebirr"
    assert prev["referenceCode"] == "TB99112233"
    assert prev["alreadyRecorded"] is False
    assert any(
        s["productId"] == prod["id"] and s["quantity"] == 5 and s["totalEtb"] == 600.0
        for s in prev["suggestions"]
    )

    # 3. Execute atomic POS checkout with L2 reference TB99112233
    r_pos = owner_client_a.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "items": [{"productId": prod["id"], "quantity": 5}],
            "tenders": [{"paymentMethod": "telebirr", "amount": 600.0, "reference": "TB99112233"}],
        },
    )
    assert r_pos.status_code == 200, r_pos.text
    pos_res = r_pos.json()
    assert pos_res["ok"] is True
    assert pos_res["tenders"]["telebirrEtb"] == 600.0

    # Verify stock deducted (10 -> 5)
    r_lookup = owner_client_a.get("/api/v1/pos/products/lookup?code=600777888999")
    assert r_lookup.status_code == 200
    assert r_lookup.json()["onHand"] == 5

    # Verify both pos.sale_completed and payment.verified events exist
    set_tenant(db_session, owner_user_a.tenant_id)
    ev_types = {
        ev.event_type
        for ev in db_session.execute(
            select(Event).where(Event.tenant_id == owner_user_a.tenant_id)
        ).scalars().all()
    }
    assert "pos.sale_completed" in ev_types
    assert "payment.verified" in ev_types

    # 4. Previewing the same SMS now flags alreadyRecorded == True
    r_prev2 = owner_client_a.post("/api/v1/pos/sms-sale-preview", json={"smsText": sms_text})
    assert r_prev2.status_code == 200
    assert r_prev2.json()["alreadyRecorded"] is True

    # 5. Replaying TB99112233 in another POS checkout or verify-digital -> 409 Conflict
    r_replay_pos = owner_client_a.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "items": [{"productId": prod["id"], "quantity": 5}],
            "tenders": [{"paymentMethod": "telebirr", "amount": 600.0, "reference": "TB99112233"}],
        },
    )
    assert r_replay_pos.status_code == 409, r_replay_pos.text
    assert "DO NOT RELEASE GOODS" in r_replay_pos.json()["detail"]

    r_replay_qr = owner_client_a.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": "https://transactioninfo.ethiotelecom.et/receipt/TB99112233"},
    )
    assert r_replay_qr.status_code == 409, r_replay_qr.text


def test_sms_sale_preview_tenant_rls_isolation(
    client: TestClient,
    db_session: Session,
    owner_user_a: User,
    owner_user_b: User,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)

    authenticate_client(client, db_session, owner_user_a)
    r_prod = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "PRIV-SMS-A",
            "barcode": "600123999111",
            "name": "Tenant A Exclusive Tea",
            "selling_price_santim": 10000,
            "cost_price_santim": 7000,
            "initial_stock": 8,
        },
    )
    assert r_prod.status_code == 201

    authenticate_client(client, db_session, owner_user_b)
    r_prev_b = client.post(
        "/api/v1/pos/sms-sale-preview",
        json={"smsText": "CBE Txn ID: FT26329TENANTB ETB 200.00"},
    )
    assert r_prev_b.status_code == 200
    data_b = r_prev_b.json()
    assert data_b["method"] == "cbe_birr"
    assert all(s["sku"] != "PRIV-SMS-A" for s in data_b["suggestions"])
