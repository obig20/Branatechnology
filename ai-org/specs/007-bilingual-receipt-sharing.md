# Architecture Blueprint: Module 007 — Bilingual (Amharic & English) WhatsApp & Bluetooth Thermal Receipt Sharing

- **Ticket**: 007-bilingual-receipt-sharing
- **Date**: 2026-11-25
- **Branch**: `feat/bilingual-receipt-sharing`
- **Owner**: 5-Department AI Software Organization (Architect Lead)
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
Ethiopian SMEs using Daily Close need immediate, verifiable receipts for both POS sales and in-person customer credit repayments without expensive desktop POS hardware:
1. **Customer Trust on Split Tenders & Credit Tabs**: Buyers paying with mixed Cash, Telebirr (`L2` vs `L4`), CBE Birr, and Credit want a crisp Amharic/English breakdown showing what was settled now, what remains unverified, and their updated open credit balance.
2. **Offline-First Android Counter Speed**: When internet drops in Addis Ababa retail shops, the cashier must still generate, WhatsApp-queue/share, or 58mm Bluetooth thermal-print the exact same formatted receipt directly from IndexedDB.
3. **Auditability**: Every receipt share (`whatsapp`, `bluetooth_thermal`, `copy`) is recorded in PostgreSQL's append-only `events` table (`receipt.shared`) with client UUID `idempotency_key` deduplication and strict Tenant RLS isolation.

---

## 2. Invariants & Architecture Rules (`ai-org/AGENTS.md`)
1. **Rule 1 — Integer Santim Math**: All receipt amounts (`unit_price_santim`, `subtotal_santim`, `discount_santim`, `total_santim`, `previous_balance_santim`, `amount_paid_santim`, `remaining_balance_santim`, `customer_open_balance_santim`) are computed strictly in integer santim (`BigInteger`) and formatted deterministically via integer `divmod(abs(santim), 100)` (`1 ETB = 100 santim`). Zero floating-point arithmetic is used in money computation or receipt text formatting.
2. **Rule 2 — Evidence Ladder Visibility**: Digital tenders (`telebirr`, `cbe`) surface their live `PaymentLine.evidence_level` (`L2` Verified + reference code vs `L4` Unverified pending SMS check) on POS receipts; Cash lines show `L3`. Credit extensions are never marked paid.
3. **Rule 3 & 8 — Forced PostgreSQL RLS**: Every receipt lookup and `log-share` operation calls `set_tenant(session, tenant_id)` and filters explicitly by `tenant_id`. Accessing or logging shares for another tenant's `invoice_id` or `payment_line_id` returns `404 Not Found`.
4. **Rule 4 — Append-Only Event Audit**: `POST /api/v1/receipts/log-share` appends `receipt.shared` events (`aggregate_type="invoice"` or `"payment_line"`) to `events` without storing raw customer phone PII in event payloads. Duplicate `idempotency_key` submissions are idempotent (`isIdempotentReplay=True`).
5. **Rule 5 — Schema Compatibility**: All source records (`tenants`, `users`, `retailers`, `invoices`, `invoice_items`, `products`, `payment_lines`, `payment_matches`, `events`) already exist in current migrations. Zero database schema changes needed.
6. **Rule 6 — Read-Only BI Boundary**: `NO_BI_CHANGES_REQUIRED` — read-only `daily_close_briefing.py` remains isolated from operational receipt sharing mutations.
7. **Rule 7 — RBAC & Tenant Scoping**: All authenticated tenant users (`owner`, `manager`, `cashier`, `storekeeper`) may retrieve or share receipts within their own tenant only.

---

## 3. Timezone & Formatting Standards
- **Ethiopia Timezone**: Server receipt timestamps convert UTC datetimes to `Africa/Addis_Ababa` (`UTC+03:00`, fallback `EAT` `timedelta(hours=3)`), yielding ISO `+03:00` and `"YYYY-MM-DD HH:MM EAT"`.
- **Supported Formats**:
  - `bilingual`: Bilingual Amharic + English UTF-8 receipt text (default for WhatsApp sharing & modal preview).
  - `am`: Amharic receipt text (`የዕለት መዝጊያ / ደረሰኝ`).
  - `en`: English receipt text.
  - `escposLines`: 32-column (`<= 32` chars/line) ASCII array tailored for 58mm Web Bluetooth ESC/POS thermal printers (avoids firmware Ge'ez codepage garbling on standard BLE printers).

---

## 4. Backend Contracts (`app/kernel/receipts.py`, `app/api/v1/`)

### 4.1 `GET /api/v1/receipts/pos/{invoice_id}` -> `POSReceiptOut`
- Validates `invoice_id` UUID (`422` if malformed), enforces `set_tenant`, loads `Invoice`, `InvoiceItem` + `Product`, `Retailer`, `Tenant`, owner phone (if configured), `PaymentMatch(CONFIRMED)` + `PaymentLine`, and `pos.sale_completed` event metadata.
- Separates checkout tenders (`row_key` starting with `pos_` or non-`repay_` matches) from later `repay_` matches so split tender breakdown accurately reflects live digital evidence promotion (`L4 -> L2` with SMS ref) and original credit added, alongside live `invoiceRemainingSantim` and total `customerOpenBalanceSantim`.
- Returns `404` if invoice does not exist for this tenant.

### 4.2 `GET /api/v1/receipts/repayment/{payment_line_id}` -> `RepaymentReceiptOut`
- Resolves repayment by `PaymentLine.id` UUID, `credit.repayment_recorded` `Event.id` UUID, or non-UUID `idempotency_key` (`row_key="repay_{key}"`) / `source_ref` within `tenant_id`.
- Reads `credit.repayment_recorded` snapshot payload (`customer_outstanding_santim`, `remaining_unallocated_santim`, `allocations`) or live invoice/match totals as fallback to compute exact integer `previousBalanceSantim`, `amountPaidSantim`, and `remainingBalanceSantim`.
- Returns `404` if repayment does not exist for this tenant (or if a non-repayment line ID is queried).

### 4.3 `POST /api/v1/receipts/log-share` -> `ReceiptLogShareOut`
- Body (`ReceiptLogShareIn`, `extra="forbid"`): `idempotencyKey`, `receiptType` (`"pos" | "repayment"`), `resourceId`, `channel` (`"whatsapp" | "bluetooth_thermal" | "copy"`), optional `language` (`"en" | "am" | "bilingual"`), optional `recipientPhone`.
- Verifies target resource ownership within `tenant_id` (`404` on cross-tenant / missing resource).
- Deduplicates by `(tenant_id, event_type="receipt.shared", payload["idempotency_key"])`; appends `receipt.shared` event with non-PII payload and returns `ReceiptLogShareOut`.

---

## 5. Offline-First PWA Architecture (`daily-close-pwa/`)
1. **IndexedDB Receipt History (`src/db.ts`, `DB_VERSION = 3`)**:
   - Adds `recent_receipts` object store (`keyPath: 'id'`, indexes on `createdAt`, `receiptType`, `idempotencyKey`) and `receipt.log_share` outbox action type so share telemetry also syncs offline-first.
2. **Offline Bilingual Receipt Formatter (`src/receipts.ts`)**:
   - Deterministic santim formatting and `Africa/Addis_Ababa` timestamp rendering.
   - `buildPosReceiptOffline` and `buildRepaymentReceiptOffline` generate identical bilingual/Amharic/English + 32-col ESC/POS representations offline immediately at transaction completion, plus `fromApiPosReceipt` / `fromApiRepaymentReceipt` adapters.
3. **WhatsApp & Web Bluetooth ESC/POS (`src/printer.ts`)**:
   - `normalizeEthiopianPhone`: converts `09...` / `07...` / `+251...` / `251...` to E.164 digits without `+` (`2519...` / `2517...`).
   - One-tap WhatsApp deep-link `https://wa.me/{phone}?text=...` (or `https://wa.me/?text=...` fallback) plus Web Share API support.
   - One-tap 58mm Web Bluetooth (`navigator.bluetooth`) ESC/POS printer driver with common GATT printer UUIDs and UTF-8/ASCII 20-byte chunked writes, plus 58mm printable CSS & copy-to-clipboard fallback.
4. **Post-Transaction Receipt Modal & Recent Receipts (`src/main.ts`, `src/styles.css`)**:
   - Opens automatically after POS Checkout and Customer Repayment (online or offline).
   - Supports live language switching (`Bilingual / ሁለቱም`, `አማርኛ`, `English`).
   - Adds **"Recent Receipts / የቅርብ ደረሰኞች"** lists with **"Receipt / ደረሰኝ"** buttons on Today and POS views.
