# Architecture Blueprint: Module 008 — Production Deployment, Power-Resilient Docker Stack & Automated PostgreSQL Backup Hardening

- **Ticket**: 008-prod-deployment-and-backups
- **Date**: 2026-11-25
- **Branch**: `chore/prod-deployment-and-backups`
- **Owner**: 5-Department AI Software Organization (Architect Lead)
- **Status**: APPROVED FOR IMPLEMENTATION

---

## 1. Context & Business Problem
Ethiopian SMEs running Daily Close on local Linux hosts or regional VPS nodes face intermittent power outages, abrupt reboots, and strict financial ledger integrity requirements:
1. **Unattended Power-Cut Recovery**: Every core service (`db`, `backend`, `telegram_bot`, `proxy`, `backup`) must restart automatically after unexpected power loss (`restart: unless-stopped`), while PostgreSQL enforces `synchronous_commit=on`, `full_page_writes=on`, and a 30s stop grace period to prevent WAL corruption.
2. **RLS Backup Trap (SEC-VULN-01)**: PostgreSQL `FORCE ROW LEVEL SECURITY` silently dumps zero rows or aborts `pg_dump` when run as the unprivileged `app` role (`NOBYPASSRLS`). Backups MUST run exclusively under the dedicated read-only `backup_role` (`BYPASSRLS`, `SELECT`-only) and MUST be continuously checksummed and restore-verified.
3. **Offline-Resilient PWA Edge**: Reverse proxy headers must prevent stale caching of `sw.js` and `index.html` while allowing full offline booting of the Android PWA when power/connectivity drops, and prompt users cleanly when updates activate.

---

## 2. Production Topology (`docker-compose.prod.yml` & `deploy/nginx.prod.conf`)
- **`db` (`postgres:16-alpine`)**:
  - `restart: unless-stopped`, `stop_grace_period: 30s`, SCRAM-SHA-256 auth, WAL crash durability flags, `pg_isready` healthcheck, persistent `pgdata_prod` volume, loopback-only host bind (`127.0.0.1:${HOST_DB_PORT:-5434}:5432`).
- **`migrate`**:
  - Runs `alembic upgrade head` once `db` is healthy and aligns `backup_role` password + read grants idempotently.
- **`backend` (`Dockerfile`, non-root user `dailyclose` UID `10001`)**:
  - Multi-worker `uvicorn app.main:app`, `restart: unless-stopped`, `APP_ENV=production`, `SESSION_COOKIE_SECURE=True`, `LOG_LEVEL=INFO`, explicit `TRUSTED_PROXY_IP` (no `*`), healthcheck on `GET /health`.
- **`telegram_bot`**:
  - Runs `python -m app.channels.telegram.bot` with `restart: unless-stopped`.
- **`proxy` (`nginx:1.27-alpine`, `deploy/nginx.prod.conf`)**:
  - Serves compiled `daily-close-pwa` static bundle cleanly (`/`), sets `Service-Worker-Allowed: /` + `Cache-Control: no-cache, no-store, must-revalidate` on `/sw.js` and `/index.html`, caches hashed `/assets/` for 1 year `immutable`, proxies `/api/`, `/health`, `/confirm-balance/`, and `/static/` to `backend:8000` over internal network, enforces TLS 1.2/1.3, HSTS, rate limiting, and strict CSP.
- **`backup` (`Dockerfile` + `postgresql-client`)**:
  - Scheduled sidecar running `scripts/backup_db.sh` + `scripts/restore_verify.sh` on a configurable interval/schedule, storing backups under persistent volume `/var/backups/dailyclose` with atomic writes and SHA-256 checksums.

---

## 3. Backup & Disaster Recovery Architecture (`scripts/`)
1. **`scripts/backup_db.sh`**:
   - Enforces `BACKUP_DB_USER` != `app` (`NOBYPASSRLS` guard) and defaults to `backup_role`.
   - Executes `pg_dump -Fc -b` into a temporary file, validates non-zero size, atomically promotes into `${BACKUP_DIR}/daily/dailyclose_daily_<UTC>.dump`, writes `.sha256` checksum, promotes Sunday/initial dumps to `${BACKUP_DIR}/weekly/`, prunes retention (`14` daily, `4` weekly), updates read-only `status.json`, and executes optional `OFFSITE_SYNC_CMD` hook.
2. **`scripts/restore_verify.sh`**:
   - Verifies `.sha256` integrity checksum on the latest dump (or given path).
   - Creates throwaway scratch DB `dailyclose_verify_<pid>`, installs a guaranteed `EXIT/INT/TERM` `DROP DATABASE` cleanup trap, restores via `pg_restore`, checks row counts (`tenants`, `users`, `invoices`, `payment_lines`, `events`) and verifies `events` immutability triggers + RLS enforcement.
3. **Adversarial Verification (`tests/adversarial/test_backup_restore.py`)**:
   - Rebuilt test Docker image includes `postgresql-client` so `test_sec_vuln_01_pg_dump_under_app_role_fails_due_to_rls`, `test_backup_and_restore_into_scratch_db`, and `scripts/backup_db.sh` + `scripts/restore_verify.sh` execute live against PostgreSQL with **0 skipped**.

---

## 4. Production Hardening & PWA Resilience
- **`app/settings.py` & `.env.production.example`**:
  - Fail-closed startup validation aborts in `APP_ENV=production` when `secret_key` uses dev/test/example placeholders (`development-only-*`, `test-secret-*`, `replace_with_*`), `database_url` contains placeholder credentials, `debug=True`, `log_level=DEBUG`, or `session_cookie_secure=False`.
- **`daily-close-pwa/`**:
  - `public/sw.js` upgraded (`daily-close-shell-v3`) with full offline navigation fallback (`/index.html`), strict `/api/` bypass, and `SKIP_WAITING` update handshake.
  - `src/register-sw.ts` + `src/main.ts` render an interactive bilingual **"Update Available / አዲስ ስሪት አለ"** reload toast whenever a new service worker activates or waits.
- **BI Boundary**: `NO_BI_CHANGES_REQUIRED`.
