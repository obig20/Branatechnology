# Module 013 — Daily Cash Expenses / Petty Cash Outflows & Controlled POS Void/Refunds

## 1. Architecture & Invariants
- **Rule 1 (Integer Santim Math):** All expense amounts, voided cash refunds, and expected cash drawer math use `BigInteger` / integer santim (`amount_santim > 0`, 1 ETB = 100 santim). Zero floating-point currency arithmetic.
- **Rule 3 & 8 (Forced PostgreSQL RLS):** Every read/write calls `set_tenant(session, tenant_id)` before querying `events`, `invoices`, `payment_lines`, `payment_matches`, or `stock_levels`.
- **Rule 4 (Append-Only Audit Ledger):**
  - `expense.recorded`: Appended to `events` with `aggregate_type="expense"`, `aggregate_id=expense_id`, `payload={expense_id, shift_date, amount_santim, category, note, reference, idempotency_key, recorded_by_role}`.
  - `pos.sale_voided`: Appended to `events` with `aggregate_type="invoice"`, `aggregate_id=invoice_id`, `payload={invoice_id, invoice_number, shift_date, total_santim, cash_refund_santim, reason, idempotency_key}`.
- **Offline Idempotency:** Both `POST /api/v1/expenses` and `POST /api/v1/pos/sales/{invoice_id}/void` deduplicate on client-generated UUID `idempotency_key` within the tenant's `events` stream.

## 2. Backend Endpoints & RBAC
1. **`POST /api/v1/expenses` & `GET /api/v1/expenses?date_str=YYYY-MM-DD`** (`app/kernel/expenses.py`, `app/api/v1/endpoints.py`):
   - Categories: `transport`, `utilities`, `supplies`, `staff_allowance`, `supplier_cash`, `other`.
   - RBAC: Cashiers can record petty cash expenses up to `100,000` santim (`1,000.00 ETB`); amounts `> 100,000` santim require `owner`, `manager`, or `admin` (`403 Forbidden`).
2. **`POST /api/v1/pos/sales/{invoice_id}/void`** (`app/kernel/pos.py`, `app/api/v1/endpoints.py`):
   - RBAC: `owner`, `manager`, or `admin` only (`403 Forbidden` for Cashiers).
   - Mandatory `reason` and UUID `idempotency_key`.
   - Atomically marks `Invoice.state = 'void'`, restores each `InvoiceItem.quantity` back to `stock_levels.quantity_on_hand` via `adjust_stock(..., movement_type=RETURN/ADJUST)`, marks linked `PaymentMatch` rows `reversed` and `PaymentLine` rows `rejected`, records `cash_refund_santim`, and emits `pos.sale_voided`.
3. **Daily Close Cash Formula (`app/kernel/daily_close.py`):**
   - `Expected Cash = Cash POS Sales + Cash Credit Repayments - Cash Expenses - Voided Cash Refunds` (exact integer santim).
   - Exposes `totalExpensesEtb`, `expenseBreakdown`, and `voidedCashRefundsEtb` in `DailyClosePreviewOut` and `DailyCloseResultOut`.

## 3. AI Business Intelligence (`app/reports/daily_close_briefing.py`)
- Strictly read-only:
  - **Part 1 (What Happened):** Adds `cash_expenses_etb`, `net_cash_flow_etb`, and `voided_sales_count`.
  - **Part 2 (Why It Happened):** Highlights top expense categories when expenses exceed 15% of daily cash inflows and flags any voided sales for owner oversight.
  - **Part 3 (What To Do Tomorrow):** Adds cost-control / audit action items when high expenses or voided sales occur.

## 4. Offline-First PWA (`daily-close-pwa/`)
- `db.ts`: Adds `expense.recorded` to `OutboxActionType` and enforces chronological FIFO replay (`pos.checkout` -> `credit.repayment` -> `expense.recorded` -> `payment.verify` -> `daily_close.submit`).
- `main.ts`: Adds **"- Record Expense / ወጪ መዝግብ"** drawer on **Today** and **Daily Close**, displays `Cash In - Expenses = Expected Cash` on **Daily Close**, and adds Owner/Manager **"Void Sale / ሽያጭ ሰርዝ"** on Recent POS Transactions.
