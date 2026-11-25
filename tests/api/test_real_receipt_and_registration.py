"""
tests/api/test_real_receipt_and_registration.py

Module 009 QA Suite:
  1. Official CBE & Telebirr QR Receipt URL extraction (FT... & TB...).
  2. Duplicate transaction ID blocking (409 Conflict — DO NOT RELEASE GOODS).
  3. New customer registration (POST /api/v1/retailers) + new product with initial_stock
     (POST /api/v1/inventory/products) + immediate POS credit sale with automatic stock deduction.
  4. Multi-tenant PostgreSQL RLS isolation across registered customers and products.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.kernel.digital_verification import parse_payment_receipt_text
from app.kernel.models import User
from tests.conftest import authenticate_client


@pytest.fixture
def owner_client_a(client: TestClient, db_session: Session, owner_user_a: User) -> TestClient:
    authenticate_client(client, db_session, owner_user_a)
    return client


def test_qr_url_extraction_cbe_and_telebirr():
    cbe_parsed = parse_payment_receipt_text("https://apps.cbe.com.et:100/?id=FT26329ABCDE12")
    assert cbe_parsed.provider == "cbe"
    assert cbe_parsed.reference == "FT26329ABCDE12"
    assert cbe_parsed.receipt_url == "https://apps.cbe.com.et:100/?id=FT26329ABCDE12"

    tb_parsed = parse_payment_receipt_text("https://transactioninfo.ethiotelecom.et/receipt/TB9988776655")
    assert tb_parsed.provider == "telebirr"
    assert tb_parsed.reference == "TB9988776655"
    assert tb_parsed.receipt_url == "https://transactioninfo.ethiotelecom.et/receipt/TB9988776655"


def test_verify_qr_url_and_block_duplicate_replay(owner_client_a: TestClient):
    # 1. Verify CBE QR URL in offline/testing mode -> honest UNVERIFIED_PENDING (L4)
    r1 = owner_client_a.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": "https://apps.cbe.com.et:100/?id=FT26329ABCDE12",
            "expectedAmountEtb": 500.0,
        },
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["provider"] == "cbe"
    assert d1["reference"] == "FT26329ABCDE12"
    assert d1["amountEtb"] == 500.0
    assert d1["evidenceLevel"] == "L4"
    assert d1["verificationSource"] == "UNVERIFIED_PENDING"

    # 2. Replay the exact same transaction ID via SMS text -> 409 Conflict
    r2 = owner_client_a.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": "Dear Customer, Txn ID: FT26329ABCDE12 ETB 500.00",
        },
    )
    assert r2.status_code == 409, r2.text
    detail = r2.json()["detail"]
    assert "already been verified" in detail
    assert "DO NOT RELEASE GOODS" in detail


def test_register_customer_and_product_then_pos_credit_sale_deducts_stock(
    owner_client_a: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)

    # 1. Register new customer via POST /api/v1/retailers
    r_cust = owner_client_a.post(
        "/api/v1/retailers",
        json={
            "name": "Bole Fresh Grocer",
            "phone": "0911223344",
            "creditLimitEtb": 25000.0,
        },
    )
    assert r_cust.status_code == 201, r_cust.text
    cust = r_cust.json()
    assert cust["ok"] is True
    assert cust["name"] == "Bole Fresh Grocer"
    assert cust["phone"] == "+251911223344"
    assert cust["creditLimitEtb"] == 25000.0

    # 2. Register new product with initial_stock = 10
    r_prod = owner_client_a.post(
        "/api/v1/inventory/products",
        json={
            "sku": "MOD009-TEFF-25",
            "barcode": "600999888777",
            "name": "Magna Teff 25kg",
            "selling_price_santim": 280000,  # 2,800.00 ETB
            "cost_price_santim": 230000,     # 2,300.00 ETB
            "initial_stock": 10,
        },
    )
    assert r_prod.status_code == 201, r_prod.text
    prod = r_prod.json()
    assert prod["total_on_hand"] == 10

    # 3. Execute immediate POS Credit Sale for 3 units (8,400.00 ETB)
    r_pos = owner_client_a.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "shopId": cust["id"],
            "items": [{"productId": prod["id"], "quantity": 3}],
            "tenders": [{"paymentMethod": "credit", "amount": 8400.0}],
        },
    )
    assert r_pos.status_code == 200, r_pos.text
    pos_data = r_pos.json()
    assert pos_data["ok"] is True
    assert pos_data["tenders"]["creditEtb"] == 8400.0

    # 4. Verify stock level automatically deducted (10 -> 7)
    r_lookup = owner_client_a.get("/api/v1/pos/products/lookup?code=600999888777")
    assert r_lookup.status_code == 200, r_lookup.text
    assert r_lookup.json()["onHand"] == 7


def test_registered_customer_and_product_rls_isolation(
    client: TestClient,
    db_session: Session,
    owner_user_a: User,
    owner_user_b: User,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("app.settings.settings.inventory_enabled", True)

    authenticate_client(client, db_session, owner_user_a)
    r_cust = client.post("/api/v1/retailers", json={"name": "Tenant A Private Shop", "phone": "0911000001"})
    assert r_cust.status_code == 201
    r_prod = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "PRIV-A-01",
            "barcode": "600000000099",
            "name": "Private SKU A",
            "selling_price_santim": 10000,
            "cost_price_santim": 8000,
            "initial_stock": 5,
        },
    )
    assert r_prod.status_code == 201

    # Switch to Tenant B
    authenticate_client(client, db_session, owner_user_b)
    r_shops_b = client.get("/api/v1/shops/overdue")
    assert r_shops_b.status_code == 200
    assert all(s["name"] != "Tenant A Private Shop" for s in r_shops_b.json())

    r_lookup_b = client.get("/api/v1/pos/products/lookup?code=600000000099")
    assert r_lookup_b.status_code == 404
