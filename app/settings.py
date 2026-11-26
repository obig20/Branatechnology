"""
app/settings.py

Typed application settings loaded from environment variables.
Secrets live ONLY in environment variables or .env (gitignored).
No secrets are ever hardcoded here.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # Trusted Proxies (SEC-05: only immediate peers in this list have X-Forwarded-For / X-Real-IP trusted)
    trusted_proxy_ip: str | None = None
    trusted_proxies: list[str] = ["127.0.0.1", "::1", "testclient"]

    # Telegram Webhook Secret
    telegram_webhook_secret: str = ""

    # CORS: browser origins allowed to call the /api/v1 JSON API (the PWA).
    # Explicit origins only — "*" is rejected because the API accepts credentials.
    # Override with CORS_ALLOWED_ORIGINS='["https://app.example.com"]'.
    cors_allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ]

    @field_validator("cors_allowed_origins")
    @classmethod
    def cors_origins_explicit(cls, v: list[str]) -> list[str]:
        if any(origin.strip() == "*" for origin in v):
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

    @model_validator(mode="after")
    def validate_production_hardening(self) -> Settings:
        if self.trusted_proxy_ip and self.trusted_proxy_ip.strip():
            tip = self.trusted_proxy_ip.strip()
            if tip not in self.trusted_proxies:
                self.trusted_proxies.append(tip)

        if self.app_env.lower() == "production":
            if self.debug:
                raise ValueError("Debug enabled not allowed in production.")
            if not self.session_cookie_secure:
                raise ValueError("Insecure cookie flag: session_cookie_secure must be True in production.")
            if self.log_level.upper() == "DEBUG":
                raise ValueError("DEBUG log level not allowed in production.")
            if len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be at least 32 characters in production.")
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
                raise ValueError("Default SECRET_KEY not allowed in production.")
            if "replace_with" in self.database_url.lower() or "replace_with" in self.database_migration_url.lower():
                raise ValueError("Placeholder password in DATABASE_URL not allowed in production.")
            insecure_db_passwords = {
                "postgres",
                "password",
                "secret",
                "changeme",
                "default",
                "dev",
                "dailyclose",
                "123456",
                "admin",
            }
            for dsn_name, dsn_val in (
                ("DATABASE_URL", self.database_url),
                ("DATABASE_MIGRATION_URL", self.database_migration_url),
            ):
                parsed_pw = urlsplit(dsn_val).password
                if parsed_pw is not None and (
                    parsed_pw.strip().lower() in insecure_db_passwords
                    or "replace_with" in parsed_pw.lower()
                ):
                    raise ValueError(f"Default/weak DB password in {dsn_name} not allowed in production.")
            if any("*" in origin for origin in self.cors_allowed_origins):
                raise ValueError("Wildcard CORS origins are not allowed in production.")
        return self


# Singleton — imported everywhere as `from app.settings import settings`
settings = Settings()
