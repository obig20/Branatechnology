#!/usr/bin/env bash
# ==============================================================================
# scripts/backup_db.sh
# Power-Safe Checksummed PostgreSQL Custom-Format Backup for Daily Close
#
# - Enforces dedicated BYPASSRLS `backup_role` (refuses RLS-restricted `app` role)
# - Atomic dump write -> promotion into daily/ & weekly/ rotation directories
# - SHA-256 checksum sidecar + atomic status.json telemetry
# - Configurable retention (default: 14 daily, 4 weekly) + optional offsite hook
# ==============================================================================

set -euo pipefail
umask 077

BACKUP_DIR="${BACKUP_DIR:-/var/backups/dailyclose}"
DB_NAME="${POSTGRES_DB:-dailyclose}"
DB_HOST="${POSTGRES_HOST:-localhost}"
DB_PORT="${POSTGRES_PORT:-5432}"
DB_USER="${BACKUP_DB_USER:-backup_role}"
DB_PASS="${BACKUP_DB_PASSWORD:-${PGPASSWORD:-${DB_SUPERUSER_PASSWORD:-}}}"
DAILY_RETENTION_COUNT="${DAILY_RETENTION_COUNT:-14}"
WEEKLY_RETENTION_COUNT="${WEEKLY_RETENTION_COUNT:-4}"

if [[ "${DB_USER}" == "app" ]]; then
  echo "[ERROR] Refusing backup as unprivileged 'app' role (NOBYPASSRLS silently produces incomplete/failing dumps)." >&2
  exit 1
fi

DAILY_DIR="${BACKUP_DIR}/daily"
WEEKLY_DIR="${BACKUP_DIR}/weekly"
TMP_DIR="${BACKUP_DIR}/tmp"
mkdir -p "${DAILY_DIR}" "${WEEKLY_DIR}" "${TMP_DIR}"
chmod 700 "${BACKUP_DIR}" "${DAILY_DIR}" "${WEEKLY_DIR}" "${TMP_DIR}"

TIMESTAMP="$(date -u +"%Y%m%d_%H%M%SZ")"
UTC_NOW="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
DAY_OF_WEEK="$(date -u +"%u")" # 7 = Sunday

TMP_DUMP="${TMP_DIR}/dailyclose_${TIMESTAMP}_$$.dump.tmp"
DAILY_DUMP="${DAILY_DIR}/dailyclose_daily_${TIMESTAMP}.dump"
DAILY_SHA="${DAILY_DUMP}.sha256"

cleanup() {
  rm -f "${TMP_DUMP}"
}
trap cleanup EXIT INT TERM

echo "[INFO] [${UTC_NOW}] Starting pg_dump -Fc of '${DB_NAME}' on ${DB_HOST}:${DB_PORT} as '${DB_USER}'..."
PGPASSWORD="${DB_PASS}" pg_dump \
  -h "${DB_HOST}" \
  -p "${DB_PORT}" \
  -U "${DB_USER}" \
  -d "${DB_NAME}" \
  -F c \
  -b \
  -f "${TMP_DUMP}"

if [[ ! -s "${TMP_DUMP}" ]]; then
  echo "[ERROR] Backup file is empty: ${TMP_DUMP}" >&2
  exit 1
fi

# Atomic move into daily backup slot after full pg_dump success
mv -f "${TMP_DUMP}" "${DAILY_DUMP}"
chmod 600 "${DAILY_DUMP}"

(
  cd "${DAILY_DIR}"
  sha256sum "$(basename "${DAILY_DUMP}")" > "$(basename "${DAILY_SHA}")"
)
chmod 600 "${DAILY_SHA}"

SHA_HASH="$(awk '{print $1}' "${DAILY_SHA}")"
DUMP_BYTES="$(wc -c < "${DAILY_DUMP}" | tr -d ' ')"
echo "[OK] Daily backup saved: ${DAILY_DUMP} (${DUMP_BYTES} bytes, sha256=${SHA_HASH})"

# Weekly promotion on Sundays or when weekly archive is initially empty
EXISTING_WEEKLY_COUNT="$(find "${WEEKLY_DIR}" -maxdepth 1 -type f -name '*.dump' | wc -l | tr -d ' ')"
if [[ "${DAY_OF_WEEK}" == "7" || "${EXISTING_WEEKLY_COUNT}" == "0" ]]; then
  WEEKLY_DUMP="${WEEKLY_DIR}/dailyclose_weekly_${TIMESTAMP}.dump"
  WEEKLY_SHA="${WEEKLY_DUMP}.sha256"
  cp -f "${DAILY_DUMP}" "${WEEKLY_DUMP}"
  chmod 600 "${WEEKLY_DUMP}"
  (
    cd "${WEEKLY_DIR}"
    sha256sum "$(basename "${WEEKLY_DUMP}")" > "$(basename "${WEEKLY_SHA}")"
  )
  chmod 600 "${WEEKLY_SHA}"
  echo "[OK] Promoted weekly backup: ${WEEKLY_DUMP}"
fi

# Prune older dumps beyond configured retention counts
prune_dir() {
  local dir="$1"
  local keep="$2"
  local files=()
  while IFS= read -r line; do
    [[ -n "${line}" ]] && files+=("${line}")
  done < <(ls -1t "${dir}"/*.dump 2>/dev/null || true)

  local total="${#files[@]}"
  if (( total > keep )); then
    for (( idx=keep; idx<total; idx++ )); do
      rm -f "${files[$idx]}" "${files[$idx]}.sha256"
    done
  fi
}

prune_dir "${DAILY_DIR}" "${DAILY_RETENTION_COUNT}"
prune_dir "${WEEKLY_DIR}" "${WEEKLY_RETENTION_COUNT}"

# Write atomic status metadata
STATUS_TMP="${TMP_DIR}/status.json.tmp"
cat > "${STATUS_TMP}" <<EOF
{
  "status": "ok",
  "last_backup_utc": "${UTC_NOW}",
  "database": "${DB_NAME}",
  "backup_user": "${DB_USER}",
  "latest_file": "${DAILY_DUMP}",
  "size_bytes": ${DUMP_BYTES},
  "sha256": "${SHA_HASH}"
}
EOF
mv -f "${STATUS_TMP}" "${BACKUP_DIR}/status.json"
chmod 600 "${BACKUP_DIR}/status.json"

# Verify SHA-256 checksum on local daily dump before offsite sync
(
  cd "${DAILY_DIR}"
  sha256sum -c "$(basename "${DAILY_SHA}")" >/dev/null
)

# Optional offsite S3/rclone sync hook (runs after local checksum verification)
if [[ -n "${BACKUP_REMOTE_S3_URI:-}" ]]; then
  echo "[INFO] Offsite backup URI configured; syncing to ${BACKUP_REMOTE_S3_URI}..."
  if command -v rclone >/dev/null 2>&1; then
    if rclone copy "${DAILY_DUMP}" "${BACKUP_REMOTE_S3_URI}" && rclone copy "${DAILY_SHA}" "${BACKUP_REMOTE_S3_URI}"; then
      echo "[OK] Offsite rclone sync complete."
    else
      echo "[WARN] Offsite rclone sync failed; local backup preserved at ${DAILY_DUMP}." >&2
    fi
  elif command -v aws >/dev/null 2>&1; then
    DEST_URI="${BACKUP_REMOTE_S3_URI%/}"
    if aws s3 cp "${DAILY_DUMP}" "${DEST_URI}/$(basename "${DAILY_DUMP}")" && aws s3 cp "${DAILY_SHA}" "${DEST_URI}/$(basename "${DAILY_SHA}")"; then
      echo "[OK] Offsite AWS S3 sync complete."
    else
      echo "[WARN] Offsite AWS S3 sync failed; local backup preserved at ${DAILY_DUMP}." >&2
    fi
  else
    echo "[WARN] BACKUP_REMOTE_S3_URI is set, but neither 'rclone' nor 'aws' CLI is installed; skipping offsite sync." >&2
  fi
elif [[ -n "${OFFSITE_SYNC_CMD:-}" ]]; then
  echo "[INFO] Running OFFSITE_SYNC_CMD hook..."
  sh -c "${OFFSITE_SYNC_CMD}"
else
  echo "[WARN] BACKUP_REMOTE_S3_URI not configured; skipping offsite sync (local backup only)." >&2
fi

echo "[SUCCESS] Daily Close backup complete."
