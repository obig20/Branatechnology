# Architecture Blueprint: Customer Credit Repayments & Mobile PWA Drawer

- **Ticket**: 001-customer-credit-repayments
- **Date**: 2026-11-24
- **Branch**: `feat/first-ai-feature`
- **Owner**: Codebase Scout & Architect Agent
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
Ethiopian SME merchants (e.g. Merkato wholesalers, kiosks, food distributors) routinely sell goods on short-term credit. Currently, Daily Close allows recording credit sales and matching bank statement payments, but merchants lack an immediate, in-person repayment flow where a shop owner pays back cash, Telebirr, or CBE transfers on the spot at the counter or in the market.

Additionally, field sales agents and shopkeepers frequently experience network fluctuations (intermittent 3G/4G). Repayments must be accepted offline, stored in the PWA IndexedDB queue with client-generated idempotency keys, and synced cleanly to the server without duplicate postings.

---

## 2. Invariants & Guardrails (AGENTS.md)
1. **Rule 1: Integer Santim Math**: All monetary amounts stored and computed in integer santim (`BigInteger`, 1 ETB = 100 santim). Decimal floats are strictly forbidden in ledger calculations and database columns.
2. **Rule 2: Evidence Ladder**: Repayments captured by cashiers have evidence level `L2` (verified cashier receipt/bank ref) or `L3` (cash counter voucher) with cashier actor credentials. Level L4 is forbidden.
3. **Rule 3 & 8: Tenant RLS Isolation**: `set_tenant(session, tenant_id)` must be invoked before executing any query. Cross-tenant access is impossible.
4. **Rule 4: Append-Only Event Ledger**: Every repayment appends an event `credit.repayment_recorded` to the `events` table.
5. **Idempotency Guard**: Repayments use a client-generated UUID `idempotency_key` mapped to `payment_lines.row_key = "repay_{idempotency_key}"`. Duplicate submissions return a 409 Conflict error without duplicating balances.
6. **RBAC**: Accessible to `cashier` and `owner` roles.

---

## 3. Database & Domain Design

### 3.1 Domain Service: `app.kernel.credits`
Create `app/kernel/credits.py` providing:
```python
def record_credit_repayment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    retailer_id: uuid.UUID,
    amount_santim: int,
    payment_method: str,       # 'cash', 'telebirr', 'cbe', 'other'
    idempotency_key: str,
    reference: str | None = None,
    notes: str | None = None,
    payment_date: date | None = None,
) -> RepaymentResult: ...
```
- **FIFO Allocation**: Queries open and partially paid invoices for `retailer_id` ordered by `due_date ASC, created_at ASC`.
- Allocates `amount_santim` across invoices:
  - If `remaining_santim <= remaining_payment`: invoice marked `PAID`.
  - If `remaining_santim > remaining_payment`: invoice marked `PARTIALLY_PAID`.
- Inserts `PaymentLine`:
  - `amount_santim`: `amount_santim`
  - `evidence_level`: `'L2'` if reference else `'L3'`
  - `source_ref`: `f"REPAY-{payment_method.upper()}-{reference or ''}"`
  - `row_key`: `f"repay_{idempotency_key}"` (triggers database `uq_payment_lines_tenant_row_key` on duplicate)
  - `state`: `'matched'`
- Inserts `PaymentMatch` per allocated invoice:
  - `state`: `'confirmed'`
  - `confirmed_by`: `user_id`
  - `confirmed_at`: `datetime.now(timezone.utc)`
- Emits `credit.repayment_recorded` in `events`.

---

## 4. REST API Contract: `app/api/v1`

### 4.1 Endpoints
- `POST /api/v1/credits/repayments`
  - Auth: Cashier or Owner (`api_auth`)
  - Request Body:
    ```json
    {
      "retailer_id": "uuid",
      "amount": 500.0,
      "payment_method": "cash",
      "idempotency_key": "c3b7a1e0-...",
      "reference": "TXN-99120",
      "notes": "Partial settlement"
    }
    ```
  - Response (200 OK):
    ```json
    {
      "ok": true,
      "repayment_id": "uuid",
      "amount_santim": 50000,
      "amount_etb": 500.0,
      "allocated_invoices": [
        {
          "invoice_id": "uuid",
          "invoice_number": "INV-261124-694CD3",
          "allocated_santim": 50000,
          "remaining_santim": 0,
          "state": "paid"
        }
      ],
      "customer_outstanding_santim": 1200000,
      "customer_outstanding_etb": 12000.0
    }
    ```

- `GET /api/v1/credits/{retailer_id}/insights`
  - Auth: Cashier or Owner (`api_auth`)
  - Response (200 OK):
    ```json
    {
      "retailer_id": "uuid",
      "retailer_name": "Merkato Kiosk - Ato Girma",
      "total_credit_extended_santim": 1750000,
      "total_repaid_santim": 500000,
      "current_outstanding_santim": 1250000,
      "recovery_rate_percent": 28.57,
      "overdue_invoices_count": 0,
      "risk_tier": "LOW",
      "next_recommended_action": "Healthy payer. Prompt settlement history."
    }
    ```

---

## 5. Frontend PWA Architecture: `daily-close-pwa`
1. **API Client (`src/api.ts`)**:
   - `recordRepayment(data: RepaymentInput): Promise<RepaymentResult>`
   - `getCreditInsights(retailerId: string): Promise<CreditInsights>`
2. **Offline Queue**:
   - In `localStorage` / `IndexedDB`, store pending repayments with `idempotency_key`.
   - When online, process queue sequentially.
3. **UI Drawer (`src/main.ts`)**:
   - Tap "Collect Payment" on any shop in Shop List or Overdue list.
   - Drawer shows customer outstanding balance, preset buttons ("Full", "50%", "Custom"), method pills (Cash, Telebirr, CBE), and instant receipt confirmation.

---

## 6. Definition of Done & Verification Gates
1. Unit & Integration test suite in `tests/test_credit_repayments.py` covers:
   - Full settlement and invoice state transition to `paid`.
   - Multi-invoice FIFO partial settlement.
   - Idempotency deduplication check.
   - Cross-tenant RLS boundary verification.
   - Event ledger append-only verification.
   - BI risk tier and recovery rate calculation.
2. `alembic check` passes (no unapplied or drifting migrations).
3. PWA build (`npm run build`) compiles with zero TypeScript errors.
