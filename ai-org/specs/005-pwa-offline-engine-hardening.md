# Architecture Blueprint: Module 005 — Harden Android PWA Offline Engine
(IndexedDB Catalog + Unified Outbox + Camera Barcode Scanner)

- **Ticket**: 005-pwa-offline-engine-hardening
- **Date**: 2026-11-24
- **Branch**: `feat/pwa-offline-indexeddb-scanner`
- **Owner**: Architect & Offline-First Systems Engineer
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
Addis Ababa and regional merchants (Merkato, Piassa, Hawassa, Adama) regularly face:
1. **Extended Internet Outages**: Daily disruptions in mobile data/fiber mean shop transactions must continue without dropping a beat.
2. **5MB LocalStorage Limitation**: `localStorage` crashes when storing catalogs of 2,000+ SKUs or hundreds of queued offline receipts.
3. **Out-of-Order Replay Race Conditions**: If a Daily Close closeout replays before earlier offline sales or credit repayments finish uploading, ledger state corrupts.
4. **Hardware Scarcity**: Many shopkeepers use their Android mobile phones without dedicated USB barcode scanners on day one.

---

## 2. Invariants & Architecture Rules (AGENTS.md)
1. **Rule 1: Integer Santim Math**: All catalog prices, inventory valuations, and customer balances stored as integer `BigInteger` santim (1 ETB = 100 santim).
2. **Rule 2: Evidence Ladder**: Offline POS tenders without verified digital reference remain `L4` unverified until confirmed via SMS or bank statement.
3. **Rule 3 & 8: PostgreSQL Multi-Tenant RLS**: `GET /api/v1/pos/catalog-sync` isolates products and customer balances via `set_tenant(session, tenant_id)`.
4. **Rule 4: Append-Only Event Ledger**: Replayed transactions emit standard domain audit events with idempotency deduplication.
5. **Rule 10: Strict Chronological Replay**: Queued events must replay FIFO by client timestamp:
   `pos.checkout` -> `credit.repayment` -> `payment.verify` -> `daily_close.submit`.

---

## 3. Storage Engine Architecture (`daily-close-pwa/src/db.ts`)
Native, typed Promise-based IndexedDB database `DailyCloseOfflineDB` (version 1):

### Object Stores:
1. `products`:
   - Key: `id` (string UUID)
   - Indexes: `sku` (unique), `barcode`, `name`
   - Fields: `id`, `sku`, `barcode`, `name`, `selling_price_santim`, `cost_price_santim`, `quantity_on_hand`, `min_stock_level`, `updated_at`
2. `customers`:
   - Key: `id` (string UUID)
   - Indexes: `name`, `phone`
   - Fields: `id`, `name`, `phone`, `telegram`, `open_balance_santim`, `overdue_days`, `updated_at`
3. `sync_outbox`:
   - Key: `idempotency_key` (string UUID)
   - Indexes: `created_at`, `status` ('pending' | 'syncing' | 'failed' | 'synced'), `action_type`
   - Fields: `idempotency_key`, `action_type`, `endpoint`, `payload`, `created_at`, `status`, `retry_count`, `last_error`

### Local Optimistic Mutation:
- When an offline sale is completed:
  - Local quantity on hand for each item in `products` is decremented immediately.
  - If a credit portion exists, customer's `open_balance_santim` is increased.
- When an offline customer repayment is recorded:
  - Customer's `open_balance_santim` is decremented immediately.
- Reconciles against authoritative server values upon successful catalog sync.

---

## 4. Backend Catalog Sync Endpoint (`app/api/v1/`)
- Endpoint: `GET /api/v1/pos/catalog-sync`
- Query param: `updated_since` (optional ISO 8601 string)
- Output Schema: `POSCatalogSyncOut`
  - `products`: List of `POSCatalogProductItem` (`id`, `sku`, `barcode`, `name`, `retailPriceSantim`, `retailPriceEtb`, `quantityOnHand`, `minStockLevel`, `updatedAt`)
  - `customers`: List of `POSCatalogCustomerItem` (`id`, `name`, `phone`, `openBalanceSantim`, `openBalanceEtb`, `updatedAt`)
  - `serverTime`: ISO 8601 timestamp for cursor storage
- Response: Filtered by tenant RLS, integer santim math throughout.

---

## 5. Android Camera Barcode Scanner (`daily-close-pwa/src/scanner.ts`)
- Leverages native browser `BarcodeDetector` API (supported in Android Chrome).
- Fallback manual entry / stream video canvas.
- Provides haptic feedback: `navigator.vibrate(40)`.
- Instant `<50ms` product lookup directly from IndexedDB `products` store.

---

## 6. QA & Definition of Done
1. `tests/api/test_offline_catalog_sync_api.py`:
   - Incremental `updated_since` sync.
   - Tenant RLS isolation.
   - Santim math validation.
   - Multi-endpoint idempotent replay test.
2. PWA build passes with 0 TypeScript errors.
3. Test suite passes at 100%.
