# Architecture Blueprint: End-of-Day "Daily Close" Reconciliation & AI Variance Briefing

- **Ticket**: 003-daily-close-reconciliation
- **Date**: 2026-11-24
- **Branch**: `feat/daily-close-reconciliation`
- **Owner**: Codebase Scout & Architect Agent
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
The core value proposition of Daily Close is that at the end of the day, an Ethiopian SME merchant (e.g. Merkato distributor, kiosk owner, pharmacy or food wholesaler) can close their physical cash drawer, compare counted physical Birr against expected cash from POS sales and credit collections, verify digital payments (Telebirr & CBE), and review net credit extended without spending hours manually cross-checking paper receipts.

Crucially, when shop closing occurs at 8:00 PM or 9:00 PM, network connectivity often fluctuates. The Daily Close submission must support offline queuing in IndexedDB with client UUID `idempotency_key` deduplication, lock the closed day against duplicate submissions, calculate exact integer santim variances, and generate an actionable 3-part AI intelligence briefing ("What Happened / Why / What To Do Tomorrow").

---

## 2. Invariants & Guardrails (AGENTS.md)
1. **Rule 1: Integer Santim Math**: Expected cash, counted cash, digital totals, credit deltas, and variances are computed and stored in integer `BigInteger` santim (1 ETB = 100 santim). Floats are strictly prohibited in ledger queries and state models.
2. **Rule 2: Evidence Ladder**: Digital transfers distinguish between `L2` verified statement/webhook references and unverified entries.
3. **Rule 3 & 8: PostgreSQL Multi-Tenant RLS**: `set_tenant(session, tenant_id)` must precede all queries.
4. **Rule 4: Append-Only Event Ledger**: Submission appends `daily_close.completed` into the `events` table with complete reconciliation payload.
5. **Day-Lock & Idempotency**: Only one active `daily_close.completed` event is permitted per date per tenant (unless explicitly reopened by an Owner). Duplicate requests return 409 Conflict or existing closeout summary.
6. **RBAC Threshold**: Variances exceeding 5,000 santim (50.00 ETB) require `manager` or `owner` role authorization.

---

## 3. Domain & Ledger Architecture (`app/kernel/daily_close.py`)

### 3.1 Preview Aggregation Logic
Given `shift_date: date`:
1. **Expected Cash**:
   - Sum of confirmed Cash `PaymentLine` records with `value_date == shift_date` (from POS checkouts and in-person credit repayments).
2. **Expected Digital Transfers**:
   - Telebirr: Sum of confirmed Telebirr `PaymentLine` records with `value_date == shift_date`.
   - CBE Birr: Sum of confirmed CBE `PaymentLine` records with `value_date == shift_date`.
   - Count of `L2` references vs unverified entries.
3. **Credit Activity**:
   - Credit issued today: sum of non-void invoices created on `shift_date` minus any immediate non-credit downpayments.
   - Credit collected today: sum of repayments recorded on `shift_date`.
   - Net receivables delta = `credit_issued - credit_collected`.

### 3.2 Submission Contract
```python
@dataclass
class DailyCloseSubmitRequest:
    idempotency_key: str
    shift_date: date
    counted_cash_santim: int
    variance_reason_note: str | None = None
```
- Computes `cash_variance_santim = counted_cash_santim - expected_cash_santim`.
- Emits `daily_close.completed` event in `events`.

---

## 4. AI Business Intelligence & Briefing (`app/reports/daily_close_briefing.py`)

Read-only 3-part daily briefing structure:
1. **What Happened Today**:
   - Gross sales, net cash collected, digital transfer total, net credit delta, and cash variance vs. 7-day average.
2. **Why It Happened**:
   - Top revenue-driving SKUs, root causes of any cash/margin variance, and credit expansion analysis.
3. **What To Do Tomorrow**:
   - Top 3 prioritized, concrete merchant actions (e.g. Low-stock reorders, overdue credit customer follow-ups, bank reference verification).

---

## 5. Offline-First PWA Screen (`daily-close-pwa/`)

1. Route `#/daily-close`:
   - Summary cards: Expected Cash, Telebirr/CBE Birr, and Credit Collected.
   - Counted Physical Cash input (large numeric input).
   - Live Cash Variance Badge:
     - Green: `Balanced / ትክክል` (0.00 ETB)
     - Red/Amber: `Short / ጉድለት` or `Over / ትርፍ` with exact ETB amount.
   - Reason note input (required if variance != 0).
   - "Submit Daily Close / የዕለት መዝጊያ ጨርስ" button.
2. Offline persistence with UUID `idempotency_key`.
3. Displays 3-part AI Daily Briefing immediately upon completion.

---

## 6. Definition of Done & QA Verification
- Pytest suite in `tests/api/test_daily_close_api.py` covering:
  - Exact santim reconciliation across POS and credit repayments.
  - Cash shortage and overage calculation.
  - Single-use idempotency key & double-close lock.
  - RBAC variance threshold check.
  - Multi-tenant RLS isolation.
  - Read-only AI briefing query.
- PWA build passes with zero TypeScript errors.
