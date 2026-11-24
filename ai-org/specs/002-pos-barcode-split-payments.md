# Architecture Blueprint: POS Checkout with Barcode Scanning & Split Payments

- **Ticket**: 002-pos-barcode-split-payments
- **Date**: 2026-11-24
- **Branch**: `feat/first-ai-feature`
- **Owner**: Codebase Scout & Architect Agent
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
Ethiopian merchants operating retail counters, wholesale stalls (e.g. Merkato, Merkato Kiosks, Bole marts) need high-speed checkout where customers scan barcodes or quickly pick fast-moving SKUs. Crucially, in Ethiopia customers frequently pay with **split tenders**—for example, paying 300 ETB in physical cash, 500 ETB via Telebirr transfer, and charging the remaining 400 ETB to an existing customer credit tab.

Furthermore, internet connectivity drops frequently at retail counters. The POS must resolve barcode lookups offline in <50ms from local cache, queue completed split-tender checkouts in IndexedDB with client-generated idempotency UUIDs, and cleanly sync without double-decrementing stock or creating duplicate ledger entries.

---

## 2. Invariants & Guardrails (AGENTS.md)
1. **Rule 1: Integer Santim Math**: All cart item prices, subtotal, discounts, tender amounts, and tax must be calculated and stored as integer `BigInteger` santim (1 ETB = 100 santim). Floats are strictly prohibited in database and domain logic.
2. **Rule 2: Evidence Ladder**: Split payment tenders carry distinct evidence levels:
   - `L2` for verified digital payment references (Telebirr, CBE Birr, bank transfer code).
   - `L3` for cashier physical cash counter vouchers.
   - Credit tenders require valid `retailer_id` and create receivable invoice debt.
   - `L4` unverified screenshots are strictly forbidden from immediate confirmation.
3. **Rule 3 & 8: PostgreSQL Multi-Tenant RLS**: `set_tenant(session, tenant_id)` must be invoked before executing any query or mutation.
4. **Rule 4: Append-Only Event Ledger**: Every checkout appends a `pos.sale_completed` event into the `events` table with complete item and split-tender payloads.
5. **Idempotency Guard**: POS checkouts accept a client-generated UUID `idempotency_key`. If replayed (e.g., on offline sync reconnection), the existing transaction result is returned without duplicate stock deduction or invoice creation.
6. **Stock Integrity**: Stock deductions occur atomically within the checkout transaction (`dispatch_stock`) preventing negative stock when constraints exist.
7. **RBAC**: Cashiers, Managers, and Owners can perform POS checkouts; price overrides or manual discounts > 10% require Manager or Owner privilege.

---

## 3. Domain & Ledger Architecture (`app/kernel/pos.py`)

### 3.1 Checkout Request & Invariants
```python
@dataclass
class POSItemIn:
    product_id: uuid.UUID
    quantity: int
    unit_price_santim: int | None = None  # None uses catalog selling_price_santim

@dataclass
class POSTenderIn:
    payment_method: str      # 'cash', 'telebirr', 'cbe', 'credit'
    amount_santim: int
    reference: str | None = None  # Telebirr Tx ID or CBE code

@dataclass
class POSCheckoutRequest:
    idempotency_key: str
    items: list[POSItemIn]
    tenders: list[POSTenderIn]
    retailer_id: uuid.UUID | None = None  # Required if credit tender > 0
    discount_santim: int = 0
    warehouse_id: uuid.UUID | None = None
    notes: str | None = None
```

### 3.2 Atomic Ledger Lifecycle
1. **Validation**:
   - `sum(tenders.amount_santim) == (cart_subtotal_santim - discount_santim)`.
   - If `credit` tender > 0, `retailer_id` is mandatory and must exist for this tenant.
   - Discounts > 10% require Manager/Owner role.
2. **Idempotency Check**:
   - Query `Invoice` or `Event` with `row_key = f"pos_{idempotency_key}"`.
   - If found, return existing checkout summary immediately.
3. **Invoice & Items Creation**:
   - Generates `Invoice` with `amount_santim = total_cart_santim`.
   - Inserts `InvoiceItem` rows computing `subtotal_santim` and `gross_profit_santim` based on product moving average `cost_price_santim`.
4. **Atomic Inventory Stock Deduction**:
   - For each item, calls `dispatch_stock(session, tenant_id=tenant_id, product_id=product_id, warehouse_id=warehouse_id, quantity=qty, invoice_id=invoice.id)`.
5. **Split Payment Allocation**:
   - For each non-credit tender (`cash`, `telebirr`, `cbe`):
     - Creates `PaymentLine` (`state='confirmed'`, `evidence_level='L2'` for digital or `'L3'` for cash).
     - Creates `PaymentMatch` linking `PaymentLine` to `Invoice` (`state='confirmed'`).
   - If non-credit tenders cover the total: `invoice.state = 'settled'`.
   - If credit tender > 0: `invoice.state = 'partially_paid'` (or `'open'` if 100% credit), leaving the exact credit portion as accounts receivable for the customer.
6. **Append Event**:
   - Emits `pos.sale_completed` in `events`.

---

## 4. REST API Contract (`app/api/v1/`)

### 4.1 Endpoints
- `POST /api/v1/pos/checkout`
  - Auth: Cashier, Manager, Owner (`api_auth`)
  - Response:
    ```json
    {
      "ok": true,
      "invoice_id": "uuid",
      "invoice_number": "INV-POS-261124-ABC",
      "total_santim": 120000,
      "total_etb": 1200.0,
      "tender_summary": {
        "cash_etb": 300.0,
        "telebirr_etb": 500.0,
        "cbe_etb": 0.0,
        "credit_etb": 400.0
      },
      "credit_balance_remaining_etb": 400.0,
      "items_count": 3
    }
    ```

- `GET /api/v1/pos/products/lookup?code={barcode_or_sku}`
  - Auth: Cashier, Manager, Owner
  - Fast barcode/SKU resolver returning product details, on-hand stock, and price.

- `GET /api/v1/pos/shift-summary?date=YYYY-MM-DD`
  - Auth: Cashier, Manager, Owner
  - BI shift intelligence: tender mix breakdown (Cash % vs Telebirr % vs Credit %), top-selling SKUs, and stock velocity reorder alerts.

---

## 5. Offline-First PWA Architecture (`daily-close-pwa/`)

1. **Local Catalog Cache (IndexedDB / localStorage)**:
   - Synchronizes product catalog (`id`, `sku`, `barcode`, `name`, `selling_price_santim`, `on_hand`) so barcode scanning resolves instantly (<50ms) even when offline.
2. **Barcode Scanner Integration**:
   - Hardware USB/Bluetooth barcode wedge support (captures rapid alphanumeric scan input followed by Enter).
   - Camera barcode scanner via `BarcodeDetector` API (or manual keyboard fallback).
3. **Split Payment Drawer**:
   - Displays real-time breakdown of Cart Total.
   - Quick tender fields: Cash, Telebirr with Ref, CBE Birr with Ref, and Customer Credit with Shop Selector.
   - Live remaining balance indicator showing exact discrepancy until tenders match total.
4. **Offline Outbox**:
   - Generates client UUID `idempotency_key = crypto.randomUUID()`.
   - If offline, stores in `dailyclose-pos-outbox` and displays "Saved offline (Queue ready)".
   - Automatically replays on network reconnect.

---

## 6. Definition of Done & QA Verification
1. Integration test suite in `tests/api/test_pos_checkout_api.py`:
   - Exact santim match invariant (sum of tenders == total).
   - Multi-tender split payment (Cash + Telebirr + Credit).
   - Single-use idempotency key replay test.
   - Atomic stock deduction in `stock_levels`.
   - Cross-tenant RLS isolation.
   - BI shift intelligence query validation.
2. `tsc --noEmit` and `npm run build` in `daily-close-pwa` pass with zero errors.
