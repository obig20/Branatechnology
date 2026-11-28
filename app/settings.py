"""
app/settings.py

Typed application settings loaded from environment variables.
Secrets live ONLY in environment variables or .env (gitignored).
No secrets are ever hardcoded here.
"""

from __future__ import annotations

import json
import sys
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _normalize_postgres_psycopg_url(url: str) -> str:
    """Ensure bare postgres:// or postgresql:// DSNs use the installed psycopg3 driver."""
    clean = url.strip()
    if clean.startswith("postgres://"):
        return "postgresql+psycopg://" + clean[len("postgres://") :]
    if clean.startswith("postgresql://"):
        return "postgresql+psycopg://" + clean[len("postgresql://") :]
    return clean


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database — app role (limited permissions, RLS applied)
    database_url: str = "postgresql+psycopg://app@localhost:5432/dailyclose_demo"

    # Database — superuser (used only by Alembic, not by the running app)
    database_migration_url: str = "postgresql+psycopg://postgres@localhost:5432/dailyclose_demo"

    # Secret key for signing tokens (min 32 chars)
    secret_key: str = "development-only-secret-key-32-chars-minimum!"
    auth_log_key: str = "default-insecure-auth-log-key-32-chars-minimum!"

    # Logging
    log_level: str = "INFO"

    # Environment (accepts APP_ENV or ENVIRONMENT env var)
    app_env: str = Field(
        default="development",
        validation_alias=AliasChoices("app_env", "environment"),
    )
    debug: bool = False

    # Testing flag (set to "true" in test environments)
    testing: bool = False

    # Feature Flags
    inventory_enabled: bool = False

    # Session & Auth Settings
    session_idle_timeout_minutes: int = 60
    session_lifetime_hours: int = 12
    session_cookie_secure: bool = False
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # Trusted Proxies (SEC-05: only immediate peers in this list have X-Forwarded-For / X-Real-IP trusted)
    trusted_proxy_ip: str | None = None
    trusted_proxies: list[str] = ["127.0.0.1", "::1", "testclient"]

    # Telegram Webhook Secret
    telegram_webhook_secret: str = ""

    # CORS: browser origins allowed to call the /api/v1 JSON API (the PWA).
    # Explicit origins only — "*" is rejected because the API accepts credentials.
    # Override with CORS_ALLOWED_ORIGINS='["https://app.example.com"]'.
    cors_allowed_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ]

    @field_validator("database_url", "database_migration_url", mode="before")
    @classmethod
    def normalize_db_driver(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Database URL must be a non-empty PostgreSQL connection string.")
        return _normalize_postgres_psycopg_url(v)

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            raw = v.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ALLOWED_ORIGINS JSON value must be a list of origin URLs.")
                return [str(item) for item in parsed]
            return [part.strip() for part in raw.split(",") if part.strip()]
        if isinstance(v, (list, tuple)):
            return [str(item) for item in v]
        raise ValueError("CORS_ALLOWED_ORIGINS must be a JSON list or comma-separated list of URLs.")

    @field_validator("cors_allowed_origins")
    @classmethod
    def cors_origins_explicit(cls, v: list[str]) -> list[str]:
        if any(origin.strip() == "*" or "*" in origin for origin in v):
            raise ValueError("CORS_ALLOWED_ORIGINS must list explicit origins; '*' is not allowed with credentials.")
        return [origin.strip().rstrip("/") for origin in v if origin.strip()]

    @field_validator("secret_key")
    @classmethod
    def secret_key_min_length(cls, v: str) -> str:
        if len(v) < 16:
            raise ValueError("SECRET_KEY must be at least 16 characters long.")
        return v

    @field_validator("log_level")
    @classmethod
    def log_level_valid(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {allowed}, got {v!r}")
        return upper

    @field_validator("session_cookie_samesite", mode="before")
    @classmethod
    def normalize_cookie_samesite(cls, v: Any) -> str:
        if v is None:
            return "lax"
        clean = str(v).strip().lower()
        if not clean:
            return "lax"
        if clean not in {"lax", "strict", "none"}:
            raise ValueError("SESSION_COOKIE_SAMESITE must be 'lax', 'strict', or 'none'.")
        return clean

    @model_validator(mode="after")
    def validate_production_hardening(self) -> Settings:
        if self.trusted_proxy_ip and self.trusted_proxy_ip.strip():
            tip = self.trusted_proxy_ip.strip()
            if tip not in self.trusted_proxies:
                self.trusted_proxies.append(tip)

        if self.app_env.lower() == "production":
            errors: list[str] = []
            if self.debug:
                errors.append("DEBUG=true is not allowed in production (set DEBUG=false).")
            if not self.session_cookie_secure:
                errors.append("SESSION_COOKIE_SECURE must be true in production (set SESSION_COOKIE_SECURE=true).")
            if self.log_level.upper() == "DEBUG":
                errors.append("LOG_LEVEL=DEBUG is not allowed in production (use INFO/WARNING/ERROR).")
            if len(self.secret_key) < 32:
                errors.append("SECRET_KEY must be at least 32 characters in production.")
            insecure_defaults = {
                "insecure-default-secret-key-32-chars!",
                "default-secret-key-change-in-production-32-chars!",
                "test-secret-key-32-chars-long-minimum!",
                "development-only-secret-key-32-chars-minimum!",
                "test-secret-key-not-for-production-use",
                "changeme",
                "default",
            }
            sec_lower = self.secret_key.lower()
            if (
                sec_lower in insecure_defaults
                or sec_lower.startswith("default")
                or sec_lower.startswith("development-only")
                or sec_lower.startswith("test-secret")
                or sec_lower.endswith("default")
                or "insecure-default" in sec_lower
                or "replace_with" in sec_lower
            ):
                errors.append("Default/dev SECRET_KEY is not allowed in production.")

            auth_lower = self.auth_log_key.strip().lower()
            if (
                len(self.auth_log_key.strip()) < 32
                or auth_lower == "default-insecure-auth-log-key-32-chars-minimum!"
                or auth_lower.startswith("default")
                or "replace_with" in auth_lower
            ):
                errors.append("AUTH_LOG_KEY must be a non-default secret (>= 32 chars) in production.")

            if (
                urlsplit(self.database_url).path.rstrip("/") == "/dailyclose_demo"
                or "replace_with" in self.database_url.lower()
                or "replace_with" in self.database_migration_url.lower()
            ):
                errors.append(
                    "Default/placeholder DATABASE_URL (dailyclose_demo / replace_with) is not allowed in production."
                )

            insecure_db_passwords = {
                "postgres",
                "password",
                "secret",
                "changeme",
                "default",
                "dev",
                "dailyclose",
                "testpass",
                "123456",
                "admin",
            }
            parsed_pw = urlsplit(self.database_url).password
            if parsed_pw is not None and (
                parsed_pw.strip().lower() in insecure_db_passwords
                or "replace_with" in parsed_pw.lower()
            ):
                errors.append("Default/weak DB password in DATABASE_URL is not allowed in production.")

            if not self.cors_allowed_origins or any("*" in origin for origin in self.cors_allowed_origins):
                errors.append("CORS_ALLOWED_ORIGINS must specify explicit non-wildcard origin URLs in production.")

            if errors:
                raise ValueError("Production configuration invalid: " + " | ".join(errors))

        if self.session_cookie_samesite == "none" and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SAMESITE='none' requires SESSION_COOKIE_SECURE=true.")
        return self


# Singleton — imported everywhere as `from app.settings import settings`
try:
    settings = Settings()
except Exception as exc:
    print(
        f"[FATAL] Daily Close failed startup configuration validation:\n{exc}",
        file=sys.stderr,
        flush=True,
    )
    raise
