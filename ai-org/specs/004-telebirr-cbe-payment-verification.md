# Architecture Blueprint: Telebirr & CBE Birr Payment Verification

- **Ticket**: 004-telebirr-cbe-payment-verification
- **Date**: 2026-11-24
- **Branch**: `feat/payment-verification`
- **Owner**: Architect & Ledger Security Engineer
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
In Ethiopian retail and distribution (e.g. Merkato, Bole, regional hubs), merchants take significant volume via mobile money and bank transfers:
- **Telebirr** (Ethio Telecom)
- **CBE Birr & CBE Mobile Banking** (Commercial Bank of Ethiopia)

A major source of financial leakage is **fake screenshots, duplicate transaction codes, or unverified cashier entries**:
1. Retailers show an edited or reused screenshot of a previous payment.
2. Cashiers ring up sales as "Telebirr" or "CBE" at the counter without recording or checking the bank reference code.
3. Wholesalers spend hours at end-of-day searching paper/SMS logs to see which digital payments actually arrived in their bank account.

Module 004 implements:
1. **SMS & Slip Parser**: Extracts provider, exact integer santim amount, reference code, payer phone/name, and date from standard Telebirr and CBE SMS messages (both English and Amharic).
2. **Single-Use Reference Deduplication**: Enforces strict unique constraints on transaction references per tenant, rejecting duplicate attempts with 409 Conflict.
3. **Evidence Promotion Engine**: Promotes valid digital transactions to `L2` verified evidence with linked reference codes, leaving unverified lines in an audit queue.
4. **BI Digital Leakage Audit**: Calculates unverified digital volume, leakage risk percentage, and surfaces an actionable manager audit queue.
5. **Mobile PWA Verification Drawer**: Allows cashiers and managers to paste SMS alerts, instant-match to pending sales/lines, and verify digital tenders in seconds.

---

## 2. Invariants & Guardrails (AGENTS.md)
1. **Rule 1: Integer Santim Math**: All amounts parsed and stored as integer `BigInteger` santim (1 ETB = 100 santim).
2. **Rule 2: Evidence Ladder**: Digital receipts verified via official reference/SMS promote payment lines from unverified (`L4`) to verified (`L2`). Receipts without verified references are never confirmed as settled.
3. **Rule 3 & 8: PostgreSQL Multi-Tenant RLS**: All queries and uniqueness constraints bound to `set_tenant(session, tenant_id)`.
4. **Rule 4: Append-Only Event Ledger**: Verification and duplicate attempts emit `payment.verified` or `payment.duplicate_flagged` events.
5. **Zero Outbound Network Dependency**: Parsers and deduplication work completely local/offline without external third-party API dependencies.

---

## 3. Domain & Schema Architecture

### 3.1 SMS / Receipt Parser (`app/kernel/digital_verification.py`)
```python
@dataclass(frozen=True)
class ParsedPaymentReceipt:
    provider: str  # 'telebirr' | 'cbe' | 'unknown'
    amount_santim: int
    reference: str
    payer_name: str | None = None
    payer_phone: str | None = None
    timestamp: datetime | None = None
    raw_text: str = ""
```
Parses:
- **Telebirr English**: `"You have received ETB <amt> from <payer> (<phone>) on <timestamp>. Transaction number: <ref>..."`
- **Telebirr Amharic**: `"ከ <payer> (<phone>) <amt> ብር በ <timestamp> ደርሶዎታል። የሂሳብ ቁጥር/ትራንዛክሽን: <ref>..."`
- **CBE Mobile/CBE Birr**: `"ETB <amt> has been transferred from <payer> to your account ... Txn ID: <ref>..."`

### 3.2 Reference Deduplication & PaymentLine Verification
```python
def verify_and_record_digital_receipt(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    raw_text: str,
    payment_line_id: uuid.UUID | None = None,
) -> DigitalVerificationResult:
```
- Checks if `reference` already exists on any `PaymentLine` for `tenant_id`:
  - If exists: raises `DuplicateDigitalReferenceError` (409 Conflict).
- If `payment_line_id` provided: updates `PaymentLine` with `evidence_level=L2`, `source_ref=reference`, and emits `payment.verified`.
- If no line provided: creates an unallocated `L2` confirmed `PaymentLine` available for matching against open invoices.

---

## 4. BI Digital Leakage Audit (`app/reports/digital_leakage_audit.py`)
Read-only queries to compute:
- `total_digital_volume_etb`
- `verified_digital_volume_etb` (`L2`)
- `unverified_digital_volume_etb` (`L4` / pending)
- `leakage_risk_rate_percent` = `(unverified / total) * 100`
- `unverified_lines`: list of transactions requiring merchant review (cashier, amount, date, source).

---

## 5. Definition of Done & QA Verification
1. Integration tests in `tests/api/test_digital_verification_api.py` covering:
   - Telebirr SMS parsing (English & Amharic).
   - CBE Birr / CBE Mobile SMS parsing.
   - Replay protection: rejecting duplicate reference submission with 409 Conflict.
   - Evidence level promotion to `L2`.
   - Multi-tenant boundary isolation.
   - BI digital leakage audit calculation.
2. PWA verification UI & `npm run build` passing with 0 errors.
