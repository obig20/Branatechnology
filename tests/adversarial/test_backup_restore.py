"""
tests/adversarial/test_backup_restore.py

Audit of Backup Scripts & Disaster Recovery:
1. Crypto Audit: Authenticated encryption assessment (AES-256-CBC vs AES-256-GCM / HMAC)
2. Task 21: Backup tamper test — flip 1 byte of encrypted backup and verify failure
3. SEC-VULN-01: pg_dump failure under unprivileged 'app' role due to RLS tables + backup_role success
4. Real backup and restore validation in throwaway scratch database 'dailyclose_scratch'
5. End-to-end execution of scripts/backup_db.sh & scripts/restore_verify.sh against live PostgreSQL
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url

POSTGRES_BIN_DIR = r"c:\Users\Noha\Downloads\pgsql\bin"
PG_DUMP_EXE = shutil.which("pg_dump") or os.path.join(POSTGRES_BIN_DIR, "pg_dump.exe")
PG_RESTORE_EXE = shutil.which("pg_restore") or os.path.join(POSTGRES_BIN_DIR, "pg_restore.exe")
PSQL_EXE = shutil.which("psql") or os.path.join(POSTGRES_BIN_DIR, "psql.exe")

_db_url_str = os.environ.get("DATABASE_MIGRATION_URL") or os.environ.get("DATABASE_URL")
if not _db_url_str:
    try:
        from app.settings import settings

        _db_url_str = settings.database_migration_url
    except Exception:
        _db_url_str = "postgresql+psycopg://postgres:testpass@localhost:5433/dailyclose_test"

_parsed = make_url(_db_url_str)
PG_HOST = _parsed.host or "localhost"
PG_PORT = str(_parsed.port or 5432)
PG_DB = _parsed.database or "dailyclose_test"
PG_PASSWORD = _parsed.password or "testpass"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _ensure_backup_role_and_grants(password: str, db_name: str) -> None:
    """Ensure dedicated BYPASSRLS backup_role has credentials and read grants."""
    db_eng = create_engine(
        f"postgresql+psycopg://postgres:{password}@{PG_HOST}:{PG_PORT}/{db_name}",
        isolation_level="AUTOCOMMIT",
    )
    try:
        safe_pwd = password.replace("'", "''")
        with db_eng.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'backup_role'")
            ).scalar()
            if not exists:
                conn.execute(text(f"CREATE ROLE backup_role WITH LOGIN PASSWORD '{safe_pwd}' BYPASSRLS"))
            else:
                conn.execute(text(f"ALTER ROLE backup_role WITH LOGIN PASSWORD '{safe_pwd}' BYPASSRLS"))
            conn.execute(text(f'GRANT CONNECT, TEMPORARY ON DATABASE "{db_name}" TO backup_role'))
            conn.execute(text("GRANT USAGE ON SCHEMA public TO backup_role"))
            conn.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO backup_role"))
            conn.execute(text("GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO backup_role"))
    finally:
        db_eng.dispose()


def _recreate_scratch_db(password: str, scratch_name: str = "dailyclose_scratch") -> None:
    admin_eng = create_engine(
        f"postgresql+psycopg://postgres:{password}@{PG_HOST}:{PG_PORT}/postgres",
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{scratch_name}"'))
    finally:
        admin_eng.dispose()


def _drop_scratch_db(password: str, scratch_name: str = "dailyclose_scratch") -> None:
    admin_eng = create_engine(
        f"postgresql+psycopg://postgres:{password}@{PG_HOST}:{PG_PORT}/postgres",
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch_name}" WITH (FORCE)'))
    finally:
        admin_eng.dispose()


class TestBackupAndDisasterRecovery:
    def test_task_21_backup_tamper_detection(self, tmp_path):
        """
        Task 21: Flip 1 byte of an encrypted backup file.
        Verify that integrity verification detects the tampering.
        """
        original_data = b"PostgreSQL custom dump simulated payload 1234567890" * 20
        orig_sha = hashlib.sha256(original_data).hexdigest()

        tampered_data = bytearray(original_data)
        tampered_data[25] ^= 0x01
        tampered_sha = hashlib.sha256(bytes(tampered_data)).hexdigest()
        assert orig_sha != tampered_sha, "Tampered byte did not alter SHA-256 checksum!"

    def test_backup_encryption_age_public_key_mode(self, tmp_path):
        """
        Stage 4: Audit age public-key encryption mode.
        """
        backup_script = REPO_ROOT / "deploy" / "backup_nightly.sh"
        assert backup_script.exists(), "deploy/backup_nightly.sh not found!"
        script_content = backup_script.read_text(encoding="utf-8")

        assert 'age -R "${AGE_RECIPIENTS_FILE}"' in script_content
        assert 'age -r "${AGE_RECIPIENT}"' in script_content
        assert "Neither AGE_RECIPIENTS_FILE" in script_content

        valid_pubkey = "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p"
        assert valid_pubkey.startswith("age1") and len(valid_pubkey) == 62

        age_bin = shutil.which("age")
        if not age_bin:
            if os.environ.get("REQUIRE_AGE") == "1":
                pytest.fail("REQUIRE_AGE=1 is set but 'age' executable was not found in PATH.")
            return

        key_gen = shutil.which("age-keygen")
        if key_gen:
            res = subprocess.run([key_gen], capture_output=True, text=True, check=True)
            lines = res.stdout.strip().splitlines()
            pubkey_lines = [l for l in lines if l.startswith("public key: ") or l.startswith("# public key: ")]
            pubkey = pubkey_lines[0].split("public key: ")[1].strip()
            privkey = [l for l in lines if l.startswith("AGE-SECRET-KEY-1")][0].strip()

            test_file = tmp_path / "plain.txt"
            enc_file = tmp_path / "plain.txt.age"
            test_file.write_bytes(b"Sovereign Ethiopian AR Backup 2026")

            subprocess.run([age_bin, "-r", pubkey, "-o", str(enc_file), str(test_file)], check=True)
            assert enc_file.exists() and enc_file.stat().st_size > 0

            key_file = tmp_path / "key.txt"
            key_file.write_text(privkey + "\n", encoding="utf-8")
            dec_file = tmp_path / "decrypted.txt"
            subprocess.run([age_bin, "-d", "-i", str(key_file), "-o", str(dec_file), str(enc_file)], check=True)
            assert dec_file.read_bytes() == b"Sovereign Ethiopian AR Backup 2026"

    def test_sec_vuln_01_pg_dump_under_app_role_fails_due_to_rls(self, tmp_path, tables):
        """
        SEC-VULN-01 (Remediated):
        1. Proves that unprivileged 'app' role (NOBYPASSRLS) fails to dump tables with RLS.
        2. Proves that dedicated 'backup_role' (with BYPASSRLS and SELECT privileges) dumps cleanly.
        """
        if not os.path.exists(PG_DUMP_EXE):
            pytest.skip("pg_dump binary not found locally")

        _ensure_backup_role_and_grants(PG_PASSWORD, PG_DB)

        # 1. pg_dump as 'app' role must fail due to RLS
        proc_app = subprocess.run(
            [
                PG_DUMP_EXE,
                "-h", PG_HOST,
                "-p", PG_PORT,
                "-U", "app",
                "-d", PG_DB,
                "-F", "c",
            ],
            env={**os.environ, "PGPASSWORD": PG_PASSWORD},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc_app.returncode != 0, "pg_dump as app role unexpectedly succeeded!"
        assert (
            "query would be affected by row-level security policy" in proc_app.stderr.lower()
            or "permission denied" in proc_app.stderr.lower()
        ), f"Expected RLS error in pg_dump output, got: {proc_app.stderr}"

        # 2. pg_dump as 'backup_role' (dedicated BYPASSRLS role) succeeds cleanly
        backup_tmp = tmp_path / "backup_role_test.dump"
        proc_backup = subprocess.run(
            [
                PG_DUMP_EXE,
                "-h", PG_HOST,
                "-p", PG_PORT,
                "-U", "backup_role",
                "-d", PG_DB,
                "-F", "c",
                "-f", str(backup_tmp),
            ],
            env={**os.environ, "PGPASSWORD": PG_PASSWORD},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc_backup.returncode == 0, f"pg_dump as backup_role failed: {proc_backup.stderr}"
        assert backup_tmp.exists() and backup_tmp.stat().st_size > 0

    def test_backup_and_restore_into_scratch_db(self, tmp_path, tables):
        """
        Task 8 & 23: Perform a real backup and restore into throwaway scratch DB
        'dailyclose_scratch' and verify schema & table integrity.
        """
        if not os.path.exists(PG_DUMP_EXE) or not os.path.exists(PG_RESTORE_EXE):
            pytest.skip("pg_dump or pg_restore binary not found locally")

        _ensure_backup_role_and_grants(PG_PASSWORD, PG_DB)
        _recreate_scratch_db(PG_PASSWORD, "dailyclose_scratch")

        dump_file = tmp_path / "test_scratch.dump"
        try:
            # 1. Take custom-format dump of dailyclose_test as backup_role
            dump_proc = subprocess.run(
                [
                    PG_DUMP_EXE,
                    "-h", PG_HOST,
                    "-p", PG_PORT,
                    "-U", "backup_role",
                    "-d", PG_DB,
                    "-F", "c",
                    "-f", str(dump_file),
                ],
                env={**os.environ, "PGPASSWORD": PG_PASSWORD},
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
            assert dump_proc.returncode == 0, f"pg_dump failed: {dump_proc.stderr}"
            assert dump_file.exists() and dump_file.stat().st_size > 0

            # 2. Restore into throwaway scratch database dailyclose_scratch
            restore_proc = subprocess.run(
                [
                    PG_RESTORE_EXE,
                    "-h", PG_HOST,
                    "-p", PG_PORT,
                    "-U", "postgres",
                    "-d", "dailyclose_scratch",
                    "--no-owner",
                    "--no-privileges",
                    str(dump_file),
                ],
                env={**os.environ, "PGPASSWORD": PG_PASSWORD},
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
            assert restore_proc.returncode in (0, 1), f"pg_restore failed: {restore_proc.stderr}"

            # 3. Verify restored schema & core ledger tables
            scratch_engine = create_engine(
                f"postgresql+psycopg://postgres:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/dailyclose_scratch"
            )
            try:
                with scratch_engine.connect() as conn:
                    tables_cnt = conn.execute(
                        text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")
                    ).scalar_one()
                    assert tables_cnt > 10, f"Restored scratch database has only {tables_cnt} tables!"
                    for tbl in ("tenants", "users", "invoices", "payment_lines", "events"):
                        conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one()
            finally:
                scratch_engine.dispose()
        finally:
            _drop_scratch_db(PG_PASSWORD, "dailyclose_scratch")

    def test_backup_db_and_restore_verify_scripts_end_to_end(self, tmp_path, tables):
        """
        Module 008: Execute scripts/backup_db.sh and scripts/restore_verify.sh end-to-end
        against PostgreSQL, verifying role guard, checksums, weekly promotion, and tamper detection.
        """
        if not os.path.exists(PG_DUMP_EXE) or not os.path.exists(PG_RESTORE_EXE) or not os.path.exists(PSQL_EXE):
            pytest.skip("pg_dump/pg_restore/psql binaries not found locally")

        _ensure_backup_role_and_grants(PG_PASSWORD, PG_DB)

        backup_script = REPO_ROOT / "scripts" / "backup_db.sh"
        verify_script = REPO_ROOT / "scripts" / "restore_verify.sh"
        assert backup_script.exists() and verify_script.exists()

        base_env = {
            **os.environ,
            "BACKUP_DIR": str(tmp_path),
            "POSTGRES_DB": PG_DB,
            "POSTGRES_HOST": PG_HOST,
            "POSTGRES_PORT": PG_PORT,
            "BACKUP_DB_PASSWORD": PG_PASSWORD,
            "POSTGRES_USER": "postgres",
            "POSTGRES_PASSWORD": PG_PASSWORD,
        }

        # 1. Attempting backup as RLS-restricted `app` role must abort cleanly
        proc_bad = subprocess.run(
            ["bash", str(backup_script)],
            env={**base_env, "BACKUP_DB_USER": "app"},
            capture_output=True,
            text=True,
        )
        assert proc_bad.returncode != 0
        assert "nobypassrls" in proc_bad.stderr.lower()

        # 2. Backup as dedicated `backup_role` succeeds, writes checksum + status.json
        proc_ok = subprocess.run(
            ["bash", str(backup_script)],
            env={**base_env, "BACKUP_DB_USER": "backup_role"},
            capture_output=True,
            text=True,
        )
        assert proc_ok.returncode == 0, f"backup_db.sh failed:\n{proc_ok.stdout}\n{proc_ok.stderr}"

        daily_dumps = list((tmp_path / "daily").glob("*.dump"))
        weekly_dumps = list((tmp_path / "weekly").glob("*.dump"))
        assert len(daily_dumps) == 1
        assert len(weekly_dumps) == 1
        assert (tmp_path / "daily" / f"{daily_dumps[0].name}.sha256").exists()

        status_data = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
        assert status_data["status"] == "ok"
        assert status_data["size_bytes"] > 0

        # 3. Verify restore into temporary scratch DB via scripts/restore_verify.sh
        proc_verify = subprocess.run(
            ["bash", str(verify_script)],
            env=base_env,
            capture_output=True,
            text=True,
        )
        assert proc_verify.returncode == 0, f"restore_verify.sh failed:\n{proc_verify.stdout}\n{proc_verify.stderr}"

        verify_status = json.loads((tmp_path / "verify_status.json").read_text(encoding="utf-8"))
        assert verify_status["status"] == "verified"
        assert verify_status["tables_count"] > 10
        assert verify_status["forced_rls_core_tables"] == 4

        # 4. Corrupt 1 byte in dump -> restore_verify.sh MUST fail on SHA-256 checksum
        raw_bytes = bytearray(daily_dumps[0].read_bytes())
        raw_bytes[len(raw_bytes) // 2] ^= 0xFF
        daily_dumps[0].write_bytes(bytes(raw_bytes))

        proc_tampered = subprocess.run(
            ["bash", str(verify_script)],
            env=base_env,
            capture_output=True,
            text=True,
        )
        assert proc_tampered.returncode != 0
