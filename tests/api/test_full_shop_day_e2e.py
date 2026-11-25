"""
tests/api/test_full_shop_day_e2e.py

End-to-End "Full Shop Day" Integration Simulation Test across Modules 001-006:
  1. Morning (Module 006): Storekeeper receives stock batch (regular + <10% margin item),
     verifies WAC integer math, margin compression alert, and offline idempotency replay.
  2. Midday (Modules 002 & 005): Cashier executes split-payment POS sale (Cash L3 +
     unverified Telebirr L4 + Customer Credit), verifies 50->40 atomic stock deduction,
     split tender math, partially_paid credit invoice, and checkout idempotency replay.
  3. Afternoon (Module 004): Cashier verifies Telebirr bilingual SMS (TB99887766) to
     promote L4 -> L2; duplicate SMS replay returns 409 Conflict & logs payment.duplicate_flagged.
  4. Late Afternoon (Module 001): Customer repays 200 ETB Cash against 300 ETB credit tab
     via /credits/{customer_id}/repayments; verifies FIFO allocation, 100 ETB remaining,
     and idempotency replay protection (409 Conflict).
  5. Closing (Modules 003 & 006 BI + Security): Preview, balanced Daily Close submit (700 ETB),
     double-close 409 lock, 3-part AI Briefing (real COGS/Gross Profit, margin compression,
     remaining 100 ETB receivable), and full Tenant B RLS boundary isolation.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory.service import create_product, create_warehouse, get_total_stock_on_hand, receive_stock
from app.kernel.enums import EvidenceLevel, InvoiceState
from app.kernel.models import Event, Invoice, PaymentLine, Retailer, Tenant, User
from app.kernel.tenant import set_tenant
from tests.conftest import authenticate_client


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _create_storekeeper(db_session: Session, tenant_id: uuid.UUID) -> User:
    set_tenant(db_session, tenant_id)
    user = User(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        role="storekeeper",
        display_name="Alpha Storekeeper",
        email="storekeeper_a@alpha.et",
        phone="+251911000010",
        created_at=_now_utc(),
    )
    db_session.add(user)
    db_session.flush()
    return user


def _create_customer(db_session: Session, tenant_id: uuid.UUID, name: str) -> Retailer:
    set_tenant(db_session, tenant_id)
    customer = Retailer(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=name,
        phone="+251911223344",
        created_at=_now_utc(),
    )
    db_session.add(customer)
    db_session.flush()
    return customer


def test_full_shop_day_end_to_end_simulation(
    client: TestClient,
    db_session: Session,
    tenant_a: Tenant,
    tenant_b: Tenant,
    owner_user_a: User,
    cashier_user_a: User,
    owner_user_b: User,
):
    today = _now_utc().date()

    # ------------------------------------------------------------------
    # Setup Tenant A catalog, warehouse, customer, and storekeeper
    # ------------------------------------------------------------------
    set_tenant(db_session, tenant_a.id)
    storekeeper_a = _create_storekeeper(db_session, tenant_a.id)
    customer_a = _create_customer(db_session, tenant_a.id, "Abebe Retail Shop")
    warehouse_a = create_warehouse(
        db_session,
        tenant_id=tenant_a.id,
        code="WH-ADDIS-01",
        name="Merkato Main Store",
        is_primary=True,
    )

    # Item 1: 0 on hand initially -> morning delivery of 50 units @ 8,000 santim cost, 12,000 retail
    prod_coffee = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="E2E-COFF-250",
        barcode="6291000000011",
        name="Yirgacheffe Roasted Coffee 250g",
        selling_price_santim=12_000,  # 120.00 ETB
        cost_price_santim=7_000,
        min_stock_level=10,
    )

    # Item 2: Seed 10 units @ 10,800 santim; morning delivery adds 10 units @ 11,600 santim
    # => WAC = (10*10800 + 10*11600) / 20 = 11,200 santim vs 12,000 retail => 6.67% margin (<10% alert)
    prod_low_margin = create_product(
        db_session,
        tenant_id=tenant_a.id,
        sku="E2E-OIL-1L",
        barcode="6291000000028",
        name="Imported Cooking Oil 1L",
        selling_price_santim=12_000,  # 120.00 ETB
        cost_price_santim=10_800,     # 108.00 ETB
        min_stock_level=5,
    )
    receive_stock(
        db_session,
        tenant_id=tenant_a.id,
        product_id=prod_low_margin.id,
        warehouse_id=warehouse_a.id,
        quantity=10,
        unit_cost_santim=10_800,
        actor_id=owner_user_a.id,
    )

    # ==================================================================
    # 1. MORNING — SUPPLIER STOCK RECEIVING (Module 006)
    # ==================================================================
    # Guard check: Cashier must be denied stock receiving (403)
    authenticate_client(client, db_session, cashier_user_a)
    r_cashier_deny = client.post(
        "/api/v1/inventory/receive-batch",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "warehouseId": str(warehouse_a.id),
            "paymentStatus": "paid_cash",
            "items": [{"productId": str(prod_coffee.id), "quantity": 5, "unitCostSantim": 8_000}],
        },
    )
    assert r_cashier_deny.status_code == 403

    authenticate_client(client, db_session, storekeeper_a)
    r_sup = client.post(
        "/api/v1/inventory/suppliers",
        json={"name": "Kaffa Highlands Wholesale", "phone": "+251911556677"},
    )
    assert r_sup.status_code == 201, r_sup.text
    supplier_id = r_sup.json()["id"]

    morning_idem = str(uuid.uuid4())
    expiry_future = (today + timedelta(days=180)).isoformat()
    receive_payload = {
        "idempotencyKey": morning_idem,
        "warehouseId": str(warehouse_a.id),
        "supplierId": supplier_id,
        "paymentStatus": "supplier_credit",
        "costingMethod": "wac",
        "items": [
            {
                "productId": str(prod_coffee.id),
                "quantity": 50,
                "unitCostSantim": 8_000,
                "batchNumber": "BATCH-COFF-AM",
                "expiryDate": expiry_future,
            },
            {
                "productId": str(prod_low_margin.id),
                "quantity": 10,
                "unitCostSantim": 11_600,
                "batchNumber": "BATCH-OIL-AM",
                "expiryDate": expiry_future,
            },
        ],
    }

    r_recv = client.post("/api/v1/inventory/receive-batch", json=receive_payload)
    assert r_recv.status_code == 200, r_recv.text
    recv_data = r_recv.json()
    assert recv_data["isIdempotentReplay"] is False
    # 50 * 8,000 + 10 * 11,600 = 400,000 + 116,000 = 516,000 santim (5,160.00 ETB)
    assert recv_data["totalCostSantim"] == 516_000

    items_by_sku = {item["sku"]: item for item in recv_data["items"]}
    assert items_by_sku["E2E-COFF-250"]["newOnHand"] == 50
    assert items_by_sku["E2E-COFF-250"]["newCostSantim"] == 8_000
    assert items_by_sku["E2E-COFF-250"]["marginCompressed"] is False

    assert items_by_sku["E2E-OIL-1L"]["newOnHand"] == 20
    assert items_by_sku["E2E-OIL-1L"]["previousCostSantim"] == 10_800
    assert items_by_sku["E2E-OIL-1L"]["newCostSantim"] == 11_200
    assert items_by_sku["E2E-OIL-1L"]["marginPctAfter"] == 6.67
    assert items_by_sku["E2E-OIL-1L"]["marginCompressed"] is True

    alerts = recv_data["marginAlertsTriggered"]
    assert len(alerts) == 1
    assert alerts[0]["sku"] == "E2E-OIL-1L"
    assert alerts[0]["costPriceSantim"] == 11_200
    assert alerts[0]["marginPct"] == 6.67

    # Offline idempotency replay protection: re-sending exact key returns existing receipt, no double stock
    r_recv_replay = client.post("/api/v1/inventory/receive-batch", json=receive_payload)
    assert r_recv_replay.status_code == 200
    replay_data = r_recv_replay.json()
    assert replay_data["isIdempotentReplay"] is True
    assert replay_data["receiptId"] == recv_data["receiptId"]

    set_tenant(db_session, tenant_a.id)
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod_coffee.id) == 50
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod_low_margin.id) == 20

    # ==================================================================
    # 2. MIDDAY — OFFLINE POS SPLIT-PAYMENT CHECKOUT (Modules 002 & 005)
    # ==================================================================
    authenticate_client(client, db_session, cashier_user_a)

    # Verify offline catalog sync endpoint reflects morning batch quantities & WAC
    r_sync = client.get("/api/v1/pos/catalog-sync")
    assert r_sync.status_code == 200
    sync_prods = {p["sku"]: p for p in r_sync.json()["products"]}
    assert sync_prods["E2E-COFF-250"]["quantityOnHand"] == 50
    assert sync_prods["E2E-COFF-250"]["costPriceSantim"] == 8_000
    assert sync_prods["E2E-OIL-1L"]["costPriceSantim"] == 11_200

    pos_idem = str(uuid.uuid4())
    pos_payload = {
        "idempotencyKey": pos_idem,
        "shopId": str(customer_a.id),
        "warehouseId": str(warehouse_a.id),
        "items": [{"productId": str(prod_coffee.id), "quantity": 10}],
        "tenders": [
            {"paymentMethod": "cash", "amount": 500.0},       # 50,000 santim (L3)
            {"paymentMethod": "telebirr", "amount": 400.0},   # 40,000 santim (initially L4 unverified)
            {"paymentMethod": "credit", "amount": 300.0},     # 30,000 santim (Customer credit tab)
        ],
    }

    r_pos = client.post("/api/v1/pos/checkout", json=pos_payload)
    assert r_pos.status_code == 200, r_pos.text
    pos_data = r_pos.json()
    assert pos_data["isIdempotentReplay"] is False
    assert pos_data["totalEtb"] == 1200.0
    assert pos_data["tenders"]["cashEtb"] == 500.0
    assert pos_data["tenders"]["telebirrEtb"] == 400.0
    assert pos_data["tenders"]["creditEtb"] == 300.0
    assert pos_data["creditRemainingEtb"] == 300.0

    invoice_id = uuid.UUID(pos_data["invoiceId"])
    set_tenant(db_session, tenant_a.id)
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod_coffee.id) == 40

    inv = db_session.execute(select(Invoice).where(Invoice.id == invoice_id)).scalar_one()
    assert inv.amount_santim == 120_000
    assert inv.state == InvoiceState.PARTIALLY_PAID.value
    assert inv.due_date == today + timedelta(days=7)

    # Confirm Telebirr line starts at L4 unverified and Cash line starts at L3
    telebirr_line = db_session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_a.id,
            PaymentLine.amount_santim == 40_000,
        )
    ).scalar_one()
    assert telebirr_line.evidence_level == EvidenceLevel.L4.value

    cash_line = db_session.execute(
        select(PaymentLine).where(
            PaymentLine.tenant_id == tenant_a.id,
            PaymentLine.amount_santim == 50_000,
        )
    ).scalar_one()
    assert cash_line.evidence_level == EvidenceLevel.L3.value

    # Offline POS replay check: zero duplicate stock deduction or invoice creation
    r_pos_replay = client.post("/api/v1/pos/checkout", json=pos_payload)
    assert r_pos_replay.status_code == 200
    assert r_pos_replay.json()["isIdempotentReplay"] is True
    assert r_pos_replay.json()["invoiceId"] == pos_data["invoiceId"]
    set_tenant(db_session, tenant_a.id)
    assert get_total_stock_on_hand(db_session, tenant_a.id, prod_coffee.id) == 40

    # ==================================================================
    # 3. AFTERNOON — DIGITAL TELEBIRR VERIFICATION & ANTI-REPLAY (Mod 004)
    # ==================================================================
    bilingual_sms = (
        f"ከ አበበ ከበደ (+251911223344) 400.00 ብር በ {today.isoformat()} ደርሶዎታል። "
        "Transaction number: TB99887766"
    )
    r_verify = client.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": bilingual_sms},
    )
    assert r_verify.status_code == 200, r_verify.text
    verify_data = r_verify.json()
    assert verify_data["evidenceLevel"] == "L2"
    assert verify_data["reference"] == "TB99887766"
    assert verify_data["provider"] == "telebirr"
    assert verify_data["amountEtb"] == 400.0
    assert verify_data["isAutoMatched"] is True
    assert verify_data["paymentLineId"] == str(telebirr_line.id)

    db_session.refresh(telebirr_line)
    assert telebirr_line.evidence_level == EvidenceLevel.L2.value

    # Duplicate SMS / reference replay -> 409 Conflict + payment.duplicate_flagged event
    r_verify_dup = client.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": bilingual_sms},
    )
    assert r_verify_dup.status_code == 409

    set_tenant(db_session, tenant_a.id)
    dup_events = db_session.execute(
        select(Event).where(
            Event.tenant_id == tenant_a.id,
            Event.event_type == "payment.duplicate_flagged",
        )
    ).scalars().all()
    assert len(dup_events) == 1

    # ==================================================================
    # 4. LATE AFTERNOON — CUSTOMER CREDIT REPAYMENT (Module 001)
    # ==================================================================
    repay_idem = str(uuid.uuid4())
    repay_payload = {
        "amount": 200.0,  # 20,000 santim Cash toward 30,000 santim tab
        "paymentMethod": "cash",
        "idempotencyKey": repay_idem,
    }
    r_repay = client.post(f"/api/v1/credits/{customer_a.id}/repayments", json=repay_payload)
    assert r_repay.status_code == 200, r_repay.text
    repay_data = r_repay.json()
    assert repay_data["amountEtb"] == 200.0
    assert repay_data["customerOutstandingEtb"] == 100.0
    assert len(repay_data["allocatedInvoices"]) == 1
    alloc = repay_data["allocatedInvoices"][0]
    assert alloc["invoiceId"] == str(invoice_id)
    assert alloc["allocatedEtb"] == 200.0
    assert alloc["remainingEtb"] == 100.0
    assert alloc["state"] == InvoiceState.PARTIALLY_PAID.value

    # Duplicate repayment idempotency key -> 409 Conflict
    r_repay_dup = client.post(f"/api/v1/credits/{customer_a.id}/repayments", json=repay_payload)
    assert r_repay_dup.status_code == 409

    # ==================================================================
    # 5. CLOSING — DAILY CLOSE PREVIEW, SUBMIT, AI BRIEFING & RLS (Mod 003 & 006)
    # ==================================================================
    authenticate_client(client, db_session, owner_user_a)

    r_prev = client.get(f"/api/v1/daily-close/preview?shift_date={today.isoformat()}")
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["expectedCashEtb"] == 700.0          # 500 POS cash + 200 credit repayment
    assert prev["expectedTelebirrEtb"] == 400.0      # L2 verified Telebirr
    assert prev["digitalL2VerifiedCount"] == 1
    assert prev["digitalUnverifiedCount"] == 0
    assert prev["creditIssuedEtb"] == 300.0          # 30,000 santim POS credit
    assert prev["creditRepaidEtb"] == 200.0          # 20,000 santim cash repayment
    assert prev["netReceivablesDeltaEtb"] == 100.0   # +300 - 200 = +100.00 ETB
    assert prev["grossSalesEtb"] == 1200.0
    assert prev["isAlreadyClosed"] is False

    close_payload = {
        "idempotencyKey": str(uuid.uuid4()),
        "shiftDate": today.isoformat(),
        "countedCashEtb": 700.0,
    }
    r_close = client.post("/api/v1/daily-close/submit", json=close_payload)
    assert r_close.status_code == 200, r_close.text
    close_data = r_close.json()
    assert close_data["cashVarianceEtb"] == 0.0
    assert close_data["expectedCashEtb"] == 700.0
    assert close_data["countedCashEtb"] == 700.0
    assert close_data["creditIssuedEtb"] == 300.0
    assert close_data["creditRepaidEtb"] == 200.0
    assert close_data["netReceivablesDeltaEtb"] == 100.0

    # Double close guard -> 409 Conflict
    r_double_close = client.post(
        "/api/v1/daily-close/submit",
        json={
            "idempotencyKey": str(uuid.uuid4()),
            "shiftDate": today.isoformat(),
            "countedCashEtb": 700.0,
        },
    )
    assert r_double_close.status_code == 409

    # AI Briefing verification (3 structured sections)
    r_brief = client.get(f"/api/v1/daily-close/briefing?shift_date={today.isoformat()}")
    assert r_brief.status_code == 200, r_brief.text
    brief = r_brief.json()

    part1 = brief["whatHappened"]
    assert part1["grossSalesEtb"] == 1200.0
    assert part1["netCashCollectedEtb"] == 700.0
    assert part1["digitalTransfersTotalEtb"] == 400.0
    assert part1["creditDeltaEtb"] == 100.0
    assert part1["cashVarianceEtb"] == 0.0
    assert part1["varianceStatus"] == "BALANCED"
    assert part1["totalCogsSantim"] == 80_000    # 10 units * 8,000 santim
    assert part1["totalCogsEtb"] == 800.0
    assert part1["grossProfitSantim"] == 40_000  # 120,000 - 80,000
    assert part1["grossProfitEtb"] == 400.0
    assert part1["grossMarginPct"] == 33.33

    part2 = brief["whyItHappened"]
    assert len(part2["topRevenueSkus"]) == 1
    assert part2["topRevenueSkus"][0]["sku"] == "E2E-COFF-250"
    assert part2["topRevenueSkus"][0]["unitsSold"] == 10
    assert "400.00 ETB" in part2["grossMarginNarrative"]
    assert "800.00 ETB COGS" in part2["grossMarginNarrative"]
    assert "100.00 ETB" in part2["creditExpansionNarrative"]

    part3 = brief["whatToDoTomorrow"]
    assert len(part3["marginCompressionAlerts"]) == 1
    assert part3["marginCompressionAlerts"][0]["sku"] == "E2E-OIL-1L"
    assert part3["marginCompressionAlerts"][0]["marginPct"] == 6.67

    actions_by_prio = {a["priority"]: a for a in part3["prioritizedActions"]}
    assert actions_by_prio[1]["category"] == "INVENTORY"
    assert "Imported Cooking Oil 1L" in actions_by_prio[1]["title"]
    assert "6.67%" in actions_by_prio[1]["description"]
    assert actions_by_prio[2]["category"] == "CREDIT_COLLECTION"
    assert "Abebe Retail Shop" in actions_by_prio[2]["title"]
    assert "100.00 ETB" in actions_by_prio[2]["description"]
    assert actions_by_prio[3]["category"] == "LIQUIDITY_AUDIT"

    # Append-only event trail completeness check
    set_tenant(db_session, tenant_a.id)
    event_types = set(
        db_session.execute(select(Event.event_type).where(Event.tenant_id == tenant_a.id)).scalars().all()
    )
    for expected_evt in (
        "inventory.stock_received",
        "pos.sale_completed",
        "payment.verified",
        "payment.duplicate_flagged",
        "credit.repayment_recorded",
        "daily_close.completed",
    ):
        assert expected_evt in event_types

    # ------------------------------------------------------------------
    # Tenant B RLS Boundary Isolation Check
    # ------------------------------------------------------------------
    authenticate_client(client, db_session, owner_user_b)

    r_b_prev = client.get(f"/api/v1/daily-close/preview?shift_date={today.isoformat()}")
    assert r_b_prev.status_code == 200
    assert r_b_prev.json()["grossSalesEtb"] == 0.0
    assert r_b_prev.json()["expectedCashEtb"] == 0.0
    assert r_b_prev.json()["isAlreadyClosed"] is False

    r_b_brief = client.get(f"/api/v1/daily-close/briefing?shift_date={today.isoformat()}")
    assert r_b_brief.status_code == 200
    assert r_b_brief.json()["whatHappened"]["grossSalesEtb"] == 0.0
    assert r_b_brief.json()["whatHappened"]["totalCogsSantim"] == 0
    assert r_b_brief.json()["whatToDoTomorrow"]["marginCompressionAlerts"] == []

    r_b_sync = client.get("/api/v1/pos/catalog-sync")
    assert r_b_sync.status_code == 200
    assert r_b_sync.json()["products"] == []
    assert r_b_sync.json()["customers"] == []

    r_b_repay = client.post(
        f"/api/v1/credits/{customer_a.id}/repayments",
        json={"amount": 50.0, "paymentMethod": "cash", "idempotencyKey": str(uuid.uuid4())},
    )
    assert r_b_repay.status_code == 404

    r_b_verify = client.post(
        "/api/v1/payments/verify-digital",
        json={"receiptTextOrReference": bilingual_sms, "paymentLineId": str(telebirr_line.id)},
    )
    assert r_b_verify.status_code == 404
