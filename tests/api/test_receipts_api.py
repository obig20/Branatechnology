"""
tests/api/test_receipts_api.py

Integration tests for Module 007 — Bilingual (Amharic & English) Receipt Sharing & Print Audit:
  - Rule 1: Exact ETB formatting from integer santim on POS & credit repayment receipts.
  - Rule 2: Evidence Ladder visibility (L2 verified vs L4 unverified digital tenders, L3 cash).
  - Rule 3 & 8: Strict Multi-Tenant PostgreSQL RLS isolation (404 across tenants).
  - Rule 4: Append-only `receipt.shared` audit events with idempotency_key deduplication and no PII.
  - Timezone: Africa/Addis_Ababa (EAT, +03:00) formatting.
  - Thermal: 32-column (58mm) ESC/POS line width invariants.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, receive_stock
from app.kernel.models import Event, PaymentLine, Retailer, Tenant, User
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


def _create_customer(db_session: Session, tenant_id: uuid.UUID, name: str, phone: str) -> Retailer:
    set_tenant(db_session, tenant_id)
    r = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=name,
        phone=phone,
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(r)
    db_session.flush()
    return r


def _seed_pos_and_credit_sale(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
) -> dict:
    set_tenant(db_session, tenant_a.id)
    wh = create_warehouse(
        db_session,
        tenant_id=tenant_a.id,
        code="WH-RCP-01",
        name="Bole Receipt Test Depot",
        is_primary=True,
    )
    customer = _create_customer(db_session, tenant_a.id, "Abebe Minimarket", "+251911223344")

    p1 = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="RCP-COFF-01",
        barcode="6297700001",
        name="Yirgacheffe Coffee 250g",
        selling_price_santim=12_000,  # 120.00 ETB
        cost_price_santim=8_000,
        min_stock_level=5,
    )
    p2 = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="RCP-HONEY-02",
        barcode="6297700002",
        name="Tigray White Honey 500g",
        selling_price_santim=19_999,  # 199.99 ETB (odd santim precision test)
        cost_price_santim=14_000,
        min_stock_level=2,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=p1.id,
        warehouse_id=wh.id,
        quantity=30,
        unit_cost_santim=8_000,
        actor_id=owner_user_a.id,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=p2.id,
        warehouse_id=wh.id,
        quantity=10,
        unit_cost_santim=14_000,
        actor_id=owner_user_a.id,
    )

    authenticate_client(client, db_session, owner_user_a)
    # 10 * 120.00 + 1 * 199.99 = 1,399.99 ETB (139,999 santim)
    # Tenders: Cash 500.00 + Telebirr 400.00 (unverified L4) + CBE 200.00 (L2 ref) + Credit 299.99
    r_pos = client.post(
        "/api/v1/pos/checkout",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "shopId": str(customer.id),
            "warehouseId": str(wh.id),
            "items": [
                {"productId": str(p1.id), "quantity": 10},
                {"productId": str(p2.id), "quantity": 1},
            ],
            "tenders": [
                {"paymentMethod": "cash", "amount": 500.00},
                {"paymentMethod": "telebirr", "amount": 400.00},
                {"paymentMethod": "cbe", "amount": 200.00, "reference": "FT2601ABC"},
                {"paymentMethod": "credit", "amount": 299.99},
            ],
        },
    )
    assert r_pos.status_code == 200, r_pos.text
    return {
        "invoiceId": r_pos.json()["invoiceId"],
        "invoiceNumber": r_pos.json()["invoiceNumber"],
        "customer": customer,
    }


def test_pos_split_tender_receipt_santim_eat_and_bilingual_formatting(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
):
    seeded = _seed_pos_and_credit_sale(client, db_session, tenant_a, owner_user_a)
    inv_id = seeded["invoiceId"]

    r = client.get(f"/api/v1/receipts/pos/{inv_id}")
    assert r.status_code == 200, r.text
    data = r.json()

    assert data["receiptType"] == "pos"
    assert data["invoiceId"] == inv_id
    assert data["receiptNumber"] == seeded["invoiceNumber"]
    assert data["shopName"] == tenant_a.name
    assert data["shopPhone"] == "+251911000001"
    assert data["customerName"] == "Abebe Minimarket"
    assert data["customerPhone"] == "+251911223344"

    # EAT timezone (+03:00)
    assert data["dateTimeIso"].endswith("+03:00")
    assert data["dateTimeEatFormatted"].endswith(" EAT")

    # Integer santim -> ETB parity
    assert data["subtotalSantim"] == 139_999
    assert data["subtotalEtb"] == 1399.99
    assert data["totalSantim"] == 139_999
    assert data["totalEtb"] == 1399.99
    assert data["creditAddedSantim"] == 29_999
    assert data["creditAddedEtb"] == 299.99
    assert data["customerOpenBalanceSantim"] == 29_999
    assert data["customerOpenBalanceEtb"] == 299.99

    # Itemized rows
    items_by_sku = {it["sku"]: it for it in data["items"]}
    assert items_by_sku["RCP-COFF-01"]["quantity"] == 10
    assert items_by_sku["RCP-COFF-01"]["subtotalSantim"] == 120_000
    assert items_by_sku["RCP-HONEY-02"]["subtotalSantim"] == 19_999

    # Split tender evidence statuses
    tenders_by_method = {t["method"]: t for t in data["tenders"]}
    assert tenders_by_method["cash"]["evidenceLevel"] == "L3"
    assert tenders_by_method["cash"]["amountSantim"] == 50_000
    assert tenders_by_method["telebirr"]["evidenceLevel"] == "L4"
    assert tenders_by_method["telebirr"]["statusLabelEn"] == "L4 Unverified"
    assert tenders_by_method["cbe"]["evidenceLevel"] == "L2"
    assert tenders_by_method["cbe"]["reference"] == "FT2601ABC"
    assert tenders_by_method["credit"]["amountSantim"] == 29_999
    assert tenders_by_method["credit"]["evidenceLevel"] is None

    # Bilingual, Amharic, English strings & 32-column thermal ESC/POS lines
    assert "ደረሰኝ / Receipt:" in data["textBilingual"]
    assert "1,399.99 ETB" in data["textBilingual"]
    assert "299.99 ETB" in data["textBilingual"]
    assert "ጥሬ ገንዘብ" in data["textAm"]
    assert "ቴሌብር" in data["textAm"]
    assert "Credit Added" in data["textEn"]
    assert "Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt" in data["textEn"]
    assert "የውስጥ የሽያጭ መመዝገቢያ — የግብር (MOR) ደረሰኝ አይደለም" in data["textAm"]
    assert "Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt" in data["textBilingual"]
    assert "የውስጥ የሽያጭ መመዝገቢያ — የግብር (MOR) ደረሰኝ አይደለም" in data["textBilingual"]
    escpos_joined = " ".join(line.strip() for line in data["escposLines"])
    assert "Internal Commercial Slip" in escpos_joined
    assert "Not an Official MOR Fiscal Tax Receipt" in escpos_joined
    assert len(data["escposLines"]) >= 10
    for line in data["escposLines"]:
        assert len(line) <= 32
        assert all(32 <= ord(ch) <= 126 for ch in line)

    # Promote unverified L4 Telebirr transfer -> L2 and confirm receipt reflects live promotion
    today = datetime.now(timezone.utc).date()
    r_ver = client.post(
        "/api/v1/payments/verify-digital",
        json={
            "receiptTextOrReference": (
                f"You have received ETB 400.00 from Abebe on {today.isoformat()}. "
                "Transaction number: TB99887766"
            )
        },
    )
    assert r_ver.status_code == 200, r_ver.text

    r_after = client.get(f"/api/v1/receipts/pos/{inv_id}")
    assert r_after.status_code == 200
    tenders_after = {t["method"]: t for t in r_after.json()["tenders"]}
    assert tenders_after["telebirr"]["evidenceLevel"] == "L2"
    assert tenders_after["telebirr"]["reference"] == "TB99887766"
    assert tenders_after["telebirr"]["statusLabelEn"] == "L2 Verified"
    assert "TB99887766" in r_after.json()["textBilingual"]


def test_credit_repayment_receipt_balances_and_lookups(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
    cashier_user_a: User,
):
    seeded = _seed_pos_and_credit_sale(client, db_session, tenant_a, owner_user_a)
    customer = seeded["customer"]

    authenticate_client(client, db_session, cashier_user_a)
    repay_idem = f"rcp-repay-{uuid.uuid4()}"
    r_repay = client.post(
        f"/api/v1/credits/{customer.id}/repayments",
        json={
            "amount": 200.00,
            "paymentMethod": "telebirr",
            "idempotencyKey": repay_idem,
            "reference": "TBREPAY01",
            "notes": "Paid at Bole shop counter",
        },
    )
    assert r_repay.status_code == 200, r_repay.text
    repayment_id = r_repay.json()["repaymentId"]

    r = client.get(f"/api/v1/receipts/repayment/{repayment_id}")
    assert r.status_code == 200, r.text
    data = r.json()

    assert data["receiptType"] == "repayment"
    assert data["repaymentId"] == repayment_id
    assert data["receiptNumber"].startswith("RCP-PAY-")
    assert data["dateTimeIso"].endswith("+03:00")
    assert data["dateTimeEatFormatted"].endswith(" EAT")
    assert data["customerName"] == "Abebe Minimarket"
    assert data["customerPhone"] == "+251911223344"

    # Exact santim math: 29,999 prior - 20,000 paid = 9,999 remaining
    assert data["previousBalanceSantim"] == 29_999
    assert data["previousBalanceEtb"] == 299.99
    assert data["amountPaidSantim"] == 20_000
    assert data["amountPaidEtb"] == 200.0
    assert data["remainingBalanceSantim"] == 9_999
    assert data["remainingBalanceEtb"] == 99.99
    assert data["paymentMethod"] == "telebirr"
    assert data["reference"] == "TBREPAY01"
    assert data["evidenceLevel"] == "L2"

    assert len(data["allocations"]) == 1
    assert data["allocations"][0]["allocatedSantim"] == 20_000
    assert data["allocations"][0]["remainingSantim"] == 9_999

    assert "የብድር ክፍያ ደረሰኝ / Credit Repayment Receipt" in data["textBilingual"]
    assert "299.99 ETB" in data["textBilingual"]
    assert "200.00 ETB" in data["textBilingual"]
    assert "99.99 ETB" in data["textBilingual"]
    assert "ቀዳሚ ዕዳ" in data["textAm"]
    assert "Remaining Balance: 99.99 ETB" in data["textEn"]
    assert "Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt" in data["textEn"]
    assert "የውስጥ የሽያጭ መመዝገቢያ — የግብር (MOR) ደረሰኝ አይደለም" in data["textAm"]
    assert "Internal Commercial Slip — Not an Official MOR Fiscal Tax Receipt" in data["textBilingual"]
    assert "የውስጥ የሽያጭ መመዝገቢያ — የግብር (MOR) ደረሰኝ አይደለም" in data["textBilingual"]
    escpos_joined = " ".join(line.strip() for line in data["escposLines"])
    assert "Internal Commercial Slip" in escpos_joined
    assert "Not an Official MOR Fiscal Tax Receipt" in escpos_joined

    for line in data["escposLines"]:
        assert len(line) <= 32
        assert all(32 <= ord(ch) <= 126 for ch in line)

    # Alternate lookups: by idempotency key & by credit.repayment_recorded event UUID
    r_by_key = client.get(f"/api/v1/receipts/repayment/{repay_idem}")
    assert r_by_key.status_code == 200
    assert r_by_key.json()["repaymentId"] == repayment_id

    set_tenant(db_session, tenant_a.id)
    ev = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "credit.repayment_recorded",
            Event.aggregate_id == customer.id,
        )
    ).scalars().first()
    assert ev is not None
    r_by_evt = client.get(f"/api/v1/receipts/repayment/{ev.id}")
    assert r_by_evt.status_code == 200
    assert r_by_evt.json()["repaymentId"] == repayment_id

    # Passing a POS payment line ID (not a repayment) must return 404
    pos_line = db_session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_a.id,
            PaymentLine.amount_santim == 50_000,
        )
    ).scalars().first()
    assert pos_line is not None
    r_wrong_type = client.get(f"/api/v1/receipts/repayment/{pos_line.id}")
    assert r_wrong_type.status_code == 404


def test_receipt_log_share_append_only_events_and_idempotency(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    owner_user_a: User,
):
    seeded = _seed_pos_and_credit_sale(client, db_session, tenant_a, owner_user_a)
    inv_id = seeded["invoiceId"]

    idemp_wa = str(uuid.uuid4())
    r_wa = client.post(
        "/api/v1/receipts/log-share",
        json={
            "idempotencyKey": idemp_wa,
            "receiptType": "pos",
            "resourceId": inv_id,
            "channel": "whatsapp",
            "language": "bilingual",
            "recipientPhone": "+251911223344",
        },
    )
    assert r_wa.status_code == 200, r_wa.text
    wa_data = r_wa.json()
    assert wa_data["ok"] is True
    assert wa_data["channel"] == "whatsapp"
    assert wa_data["isIdempotentReplay"] is False

    # Replay same idempotencyKey -> deduplicated, same eventId
    r_wa_dup = client.post(
        "/api/v1/receipts/log-share",
        json={
            "idempotencyKey": idemp_wa,
            "receiptType": "pos",
            "resourceId": inv_id,
            "channel": "whatsapp",
            "language": "bilingual",
        },
    )
    assert r_wa_dup.status_code == 200
    assert r_wa_dup.json()["isIdempotentReplay"] is True
    assert r_wa_dup.json()["eventId"] == wa_data["eventId"]

    # Log Bluetooth Thermal & Copy channels
    for ch in ("bluetooth_thermal", "copy"):
        r_ch = client.post(
            "/api/v1/receipts/log-share",
            json={
                "idempotencyKey": str(uuid.uuid4()),
                "receiptType": "pos",
                "resourceId": inv_id,
                "channel": ch,
                "language": "en",
            },
        )
        assert r_ch.status_code == 200
        assert r_ch.json()["channel"] == ch

    # Verify append-only events table (no phone PII stored in payload)
    set_tenant(db_session, tenant_a.id)
    share_events = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "receipt.shared",
            Event.aggregate_id == uuid.UUID(inv_id),
        )
    ).scalars().all()
    assert len(share_events) == 3
    for ev in share_events:
        assert "recipient_phone" not in ev.payload
        assert "+251911223344" not in str(ev.payload)

    # Unsupported channel rejected cleanly
    r_bad = client.post(
        "/api/v1/receipts/log-share",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "receiptType": "pos",
            "resourceId": inv_id,
            "channel": "fax",
        },
    )
    assert r_bad.status_code == 422


def test_receipts_strict_tenant_b_rls_isolation(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    tenant_b: Tenant,
    owner_user_a: User,
    owner_user_b: User,
):
    seeded = _seed_pos_and_credit_sale(client, db_session, tenant_a, owner_user_a)
    inv_id = seeded["invoiceId"]
    customer = seeded["customer"]

    r_repay = client.post(
        f"/api/v1/credits/{customer.id}/repayments",
        json={
            "amount": 100.00,
            "paymentMethod": "cash",
            "idempotencyKey": str(uuid.uuid4()),
        },
    )
    assert r_repay.status_code == 200
    repayment_id = r_repay.json()["repaymentId"]

    # Switch authentication to Tenant B
    authenticate_client(client, db_session, owner_user_b)

    assert client.get(f"/api/v1/receipts/pos/{inv_id}").status_code == 404
    assert client.get(f"/api/v1/receipts/repayment/{repayment_id}").status_code == 404
    assert (
        client.post(
            "/api/v1/receipts/log-share",
            json={
                "idempotencyKey": str(uuid.uuid4()),
                "receiptType": "pos",
                "resourceId": inv_id,
                "channel": "whatsapp",
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/receipts/log-share",
            json={
                "idempotencyKey": str(uuid.uuid4()),
                "receiptType": "repayment",
                "resourceId": repayment_id,
                "channel": "bluetooth_thermal",
            },
        ).status_code
        == 404
    )
