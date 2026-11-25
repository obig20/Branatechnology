# Architecture Blueprint: Module 006 — Stock Receiving, Supplier Purchase Orders & True Gross Margin BI

- **Ticket**: 006-stock-receiving-suppliers
- **Date**: 2026-11-25
- **Branch**: `feat/stock-receiving-suppliers`
- **Owner**: 5-Department AI Software Organization (Architect Lead)
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
Ethiopian wholesale & retail merchants must connect physical incoming supplier deliveries directly to their inventory ledger, unit cost history, and daily P&L intelligence:
1. **Unrecorded Cost Inflation (Silent Margin Erosion)**: When a supplier raises wholesale prices on cooking oil, sugar, or fast-moving staples, selling at old retail prices silently erodes margin below sustainable levels or turns unit economics negative.
2. **Offline Storeroom Receiving**: Storekeepers often receive truckloads in back-rooms or warehouses with weak mobile connectivity, needing barcode scanning and queued offline batch receipts stored in IndexedDB with strict idempotency.
3. **True Profit vs. Cashflow in Daily Close**: End-of-day briefings must display real Cost of Goods Sold (COGS) and Gross Margin % alongside drawer cash reconciliation, plus actionable margin compression and near-expiry/overstock alerts.

---

## 2. Invariants & Architecture Rules (`ai-org/AGENTS.md`)
1. **Rule 1 — Integer Santim Math**: All product costs (`cost_price_santim`, `unit_cost_santim`, `total_cost_santim`), moving weighted average costs (WAC), COGS, and gross profits are stored and computed in `BigInteger` integer santim (`1 ETB = 100 santim`). Inbound ETB amounts convert via `Decimal` (`etb_to_santim_non_negative`), never binary floats.
2. **Rule 2 — Evidence Ladder**: Supplier payments track verifiable evidence tiers:
   - `paid_transfer`: Requires non-empty bank/Telebirr reference code (`L2` evidence).
   - `paid_cash`: Drawer cash payout (`L3` evidence).
   - `supplier_credit`: Open payable tracked against supplier order (`evidence_level = None`).
3. **Rule 3 & 8 — Forced PostgreSQL RLS**: Every query and write executes under `set_tenant(session, tenant_id)`. Supplier, warehouse, PO, and product IDs belonging to other tenants are unreachable (`404 Not Found`).
4. **Rule 4 — Append-Only Event Log & Ledger**: Stock receiving creates immutable `StockMovement(movement_type="receipt")` ledger rows and appends `inventory.stock_received` events to `events`.
5. **Rule 5 — Schema Compatibility**: All normalized inventory, batch, movement, supplier, and purchase order tables created in migration `0012_inventory_foundation` already provide the required columns and constraints with `FORCE ROW LEVEL SECURITY`. Zero destructive schema changes required.
6. **Rule 6 — Read-Only AI BI Boundary**: Margin health, gross profit, margin compression, and near-expiry/overstock alerts in `app/reports/daily_close_briefing.py` and `app/inventory/analytics.py` perform strictly read-only queries.
7. **Rule 7 — RBAC Enforcement**:
   - Allowed to receive stock batches & manage suppliers: `owner`, `manager`, `admin`, `warehouse_manager`, `storekeeper`.
   - `cashier` and `accountant` receive HTTP `403 Forbidden` on stock mutation endpoints and have the UI action hidden in the PWA.
8. **Offline Idempotency (`idempotency_key`)**: Duplicate client retries carrying the same `idempotencyKey` return `200 OK` with `isIdempotentReplay: true` and the original receipt summary without double-incrementing `stock_levels` or re-averaging unit costs.

---

## 3. Backend Domain & API Contracts

### 3.1 Domain Service (`app/inventory/service.py`)
- Enhance `receive_stock(...)`:
  - Trigger `ProductBatch` creation/update whenever `batch_number` OR `expiry_date` OR `product.is_batch_tracked` is provided, ensuring expiry tracking works even for ad-hoc perishable deliveries.
- Add `receive_stock_batch(...)`:
  - Parameters: `tenant_id`, `actor_id`, `user_role`, `idempotency_key`, `warehouse_id` (defaults to primary/active warehouse), `supplier_id`, `purchase_order_id`, `payment_status`, `payment_reference`, `supplier_invoice_number`, `notes`, `items`.
  - Atomic single-transaction execution:
    1. RBAC guard checking `STOCK_RECEIVE_ALLOWED_ROLES`.
    2. Idempotency check on `events` (`event_type="inventory.stock_received"`, `payload["idempotency_key"]`).
    3. Validate warehouse, supplier (if provided), existing PO (if provided), and all product items.
    4. Validate `payment_status in {"paid_cash", "paid_transfer", "supplier_credit"}` and non-empty `payment_reference` when `paid_transfer`.
    5. Loop items calling `receive_stock(...)`: increments `StockLevel.quantity_on_hand`, updates `Product.cost_price_santim` using Moving Weighted Average Cost in integer santim, logs immutable `StockMovement(receipt)`, logs batch/expiry.
    6. When `supplier_id` is supplied (and no existing `purchase_order_id`), creates a `PurchaseOrder(status="received")` and `PurchaseOrderItem` rows for procurement history; when `purchase_order_id` is provided, advances `quantity_received` and PO `status`.
    7. Detects any immediate margin compression (`margin < 10%` after landed cost update).
    8. Emits `inventory.stock_received` append-only event.

### 3.2 REST Endpoints (`app/api/v1/endpoints.py` & `app/api/v1/inventory.py`)
- `POST /api/v1/inventory/receive-batch` -> `ReceiveBatchOut`
- `GET /api/v1/inventory/suppliers` -> supplier list (including active payment terms & tracked credit payable summary)
- `POST /api/v1/inventory/suppliers` -> create supplier (`201 Created`, `403` for Cashiers, `409` on duplicate name)
- `GET /api/v1/inventory/margin-health` -> `MarginHealthOut` (read-only BI report)

---

## 4. Read-Only BI & Daily Close Enhancements
- **`app/inventory/analytics.py` (`compute_inventory_margin_health`)**:
  - Aggregates 30-day revenue, COGS, gross profit, and margin % strictly in integer santim before ETB conversion.
  - Flags **Margin Compression Alerts** (`margin < 10%` warning, `< 5%` high, `< 0%` critical below cost), surfacing recent landed cost jumps and exact recommended minimum selling price to recover a 15% margin.
  - Flags **Near-Expiry / Expired Batch Alerts** (batches expiring within 30 days) and **Overstocked SKU Alerts** (`on_hand > max_stock_level` or Days Inventory Remaining > 90) with bundle/discount action text.
- **`app/reports/daily_close_briefing.py`**:
  - Adds daily `total_cogs_etb`, `gross_profit_etb`, `gross_margin_pct`, `gross_margin_narrative`, `margin_compression_alerts`, and `batch_health_alerts` to `DailyCloseBriefingReport` while preserving `Part1WhatHappened`, `Part2WhyItHappened`, and `Part3WhatToDoTomorrow` priority/category invariants.

---

## 5. Offline-First Android PWA (`daily-close-pwa/`)
1. **IndexedDB Upgrade (`src/db.ts`, DB version 2)**:
   - Add `suppliers` object store.
   - Add `'inventory.receive_batch'` to `OutboxActionType`.
   - Add `receiveLocalStock(productId, quantity, unitCostSantim)` applying deterministic integer-santim Moving Weighted Average Cost locally when offline.
2. **Receive Stock Drawer (`src/main.ts`, `src/styles.css`)**:
   - Accessible from the Inventory tab via **"Receive Stock / ዕቃ መቀበያ"** button (hidden cleanly for `cashier` role).
   - Offline-resilient Inventory view (falls back to IndexedDB products & suppliers when offline inside storerooms).
   - Reuses `openCameraBarcodeScanner` (`scanner.ts`) and `<50ms` `findProductByCode` (`db.ts`), supports manual SKU/name picking, per-line qty + unit cost ETB + batch/expiry inputs, live margin compression indicator, supplier payment mode (`paid_cash`, `paid_transfer` with L2 reference, `supplier_credit`), and FIFO IndexedDB outbox queuing.

---

## 6. QA Verification Matrix (`tests/api/test_stock_receiving_api.py`)
1. Atomic multi-line stock receiving with batch/expiry + `paid_transfer` L2 reference & Moving Weighted Average Cost integer santim math.
2. `supplier_credit` receiving creating completed `PurchaseOrder` + payable metadata in `inventory.stock_received` event.
3. Duplicate `idempotencyKey` replay protection (`isIdempotentReplay=True`, zero duplicate stock increments or cost drift).
4. RBAC enforcement (`storekeeper` / `warehouse_manager` / `manager` / `owner` allowed; `cashier` -> `403 Forbidden`).
5. Multi-tenant RLS isolation (cross-tenant supplier/warehouse/product IDs rejected with `404`; margin-health & suppliers isolated).
6. Read-only BI verification: restocking at higher cost compresses retail margin `< 10%` and surfaces actionable alerts in `GET /api/v1/inventory/margin-health` and `GET /api/v1/daily-close/briefing`, plus near-expiry/overstock alerts.
7. Docker `pytest` full regression suite + `tsc --noEmit` + `npm run build`.
