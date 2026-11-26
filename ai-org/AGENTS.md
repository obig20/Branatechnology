# Daily Close — Automated AI Engineering Organization SOP

## 1. Mission & Product Context
Daily Close is a unified business operating and intelligence platform for Ethiopian SMEs.
It combines POS, inventory management, customer credit/repayment tracking, payment verification (Telebirr, CBE Birr, bank transfers), double-entry accounting, and AI business intelligence.
Core goal: Help merchants record what happened, understand why it happened, and know what to do next.

## 2. Locked Tech Stack (Do Not Replace)
- **Repository Structure:** Single canonical monorepo in `daily-close` containing backend (`app/`, `tests/`, `alembic/`) and single frontend PWA in `daily-close-pwa/`.
- **Backend:** Python 3.12+, FastAPI, PostgreSQL 16+, SQLAlchemy (async/ORM matching existing codebase), Alembic, Pydantic v2.
- **Frontend:** TypeScript, Vite, Progressive Web App (PWA) under `daily-close-pwa/`.
- **Platform Priority:** Mobile-first PWA optimized for Android phones, scaling cleanly to tablet and desktop POS.
- **Infrastructure:** Docker & Docker Compose.

## 3. Non-Negotiable Architecture Rules
1. **Preserve Working Code:** Inspect existing models, routes, services, and components before writing code. NEVER rewrite working modules or introduce competing libraries without explicit justification.
2. **Financial Precision:** Use `Decimal` (Python) and `NUMERIC(14, 2)` or integer santim `BigInteger` (PostgreSQL) for all ETB currency amounts, taxes, and inventory valuations. Never use `float` for money.
   > *Codebase Invariant (Rule 1):* The core ledger tables (`invoices`, `payment_lines`, `payment_matches`, `stock_levels`) store all monetary amounts as integer santim (`BigInteger`, where 1 ETB = 100 santim). Maintain strict parity with this representation across ledger services.
3. **Offline-First & Idempotent Sync:**
   - Every offline action (POS sale, credit entry, repayment, stock adjustment) created in the PWA MUST store a client-generated UUID (`idempotency_key`) in IndexedDB.
   - FastAPI sync endpoints MUST safely handle duplicate retries without double-deducting stock or double-posting ledger entries.
4. **Role-Based Access Control (RBAC):** Enforce permissions (e.g., Owner, Manager, Cashier, Storekeeper) on both FastAPI route dependencies and React UI guards.
5. **Safe Migrations:** All DB schema changes require an Alembic migration tested with both `alembic upgrade head` and `alembic downgrade -1`.
6. **AI BI Read-Only Boundary:** Business intelligence and insight services must only read aggregated/analytical data—never mutate financial ledger or inventory tables directly.

## 4. Definition of Done (QA Gate)
No task is complete until:
- Backend passes `pytest` and `alembic check`.
- Frontend passes `tsc --noEmit` and `npm run build` (including PWA service worker build).
- All changes are scoped cleanly to the requested feature ticket.
