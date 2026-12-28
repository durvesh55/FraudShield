"""Application settings, loaded from environment variables (prefix FS_) or backend/.env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRETS = {"", "change-me", "changeme", "secret", "dev-secret"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FS_", env_file=(".env",), env_file_encoding="utf-8", extra="ignore"
    )

    # demo: simulated data behind a public link (deploy/share.py). As strict as production, but without Redis.
    env: Literal["development", "test", "demo", "production"] = "development"
    app_name: str = "FraudShield"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://fraudshield_app:fraudshield_app@localhost:5432/fraudshield"
    database_admin_url: str | None = None  # owner role, used only by migrations / maintenance
    db_pool_size: int = 10

    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = "change-me"
    jwt_issuer: str = "fraudshield"
    jwt_audience: str = "fraudshield-api"
    access_token_ttl_minutes: int = 10
    refresh_token_ttl_days: int = 7

    # Encrypts two-factor secrets. Separate from the signing secret, which can then be rotated freely.
    encryption_key: str | None = None

    # Address people use, for links in emails. Never taken from a request, whose Host header can be forged.
    public_url: str = "http://127.0.0.1:5173"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: str | None = None
    mail_from: str = "FraudShield <no-reply@localhost>"
    allow_registration: bool = True

    cookie_secure: bool = True
    cors_origins: list[str] = Field(default_factory=list)

    data_dir: Path = Path("./data")
    max_upload_mb: int = 25
    # database: also keep evidence and models in PostgreSQL, for hosts without a lasting disk
    file_store: Literal["disk", "database"] = "disk"

    # Rate limits (requests per window)
    login_rate_per_minute: int = 10
    login_failures_before_lockout: int = 5
    lockout_minutes: int = 15
    api_rate_per_minute: int = 1200
    ingest_rate_per_minute: int = 6000

    seed_demo_password: str | None = None
    # A viewer of a demo organization that anyone may sign in as without a password. Never in production.
    demo_visitor_email: str | None = None
    log_level: str = "INFO"

    @property
    def evidence_dir(self) -> Path:
        return self.data_dir / "evidence"

    @property
    def model_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def is_public(self) -> bool:
        return self.env in ("demo", "production")

    def is_demo_visitor(self, email: str) -> bool:
        """Ignores case, as the email column does. Otherwise a capital letter here would unlock the shared account."""
        return bool(self.demo_visitor_email) and email.casefold() == self.demo_visitor_email.strip().casefold()

    @property
    def mail_available(self) -> bool:
        return bool(self.smtp_host) or not self.is_public  # elsewhere messages go to a local folder

    @property
    def registration_available(self) -> bool:
        return self.allow_registration and self.mail_available

    @model_validator(mode="after")
    def _guard_production(self) -> Settings:
        if self.is_public:
            if self.jwt_secret in _INSECURE_SECRETS or len(self.jwt_secret) < 32:
                raise ValueError("FS_JWT_SECRET must be set to a strong value (>=32 chars) in production")
            if len(self.encryption_key or "") < 32 or self.encryption_key == self.jwt_secret:
                raise ValueError("FS_ENCRYPTION_KEY must be set (>=32 chars) and differ from FS_JWT_SECRET")
            if self.smtp_host and self.smtp_security == "none":
                raise ValueError("FS_SMTP_SECURITY must be starttls or tls in production")
            if self.smtp_host and not self.public_url.startswith("https://"):
                raise ValueError("FS_PUBLIC_URL must be the https address people use")
            if self.is_production and self.redis_url.startswith("memory://"):
                raise ValueError("In-memory Redis is not allowed in production")
            if self.is_production and self.demo_visitor_email:
                raise ValueError("FS_DEMO_VISITOR_EMAIL opens an account to everyone, so it is not allowed in production")
            if not self.cookie_secure:
                raise ValueError("FS_COOKIE_SECURE must be true in production")
        if "*" in self.cors_origins:
            # With credentials allowed, a wildcard lets any website read responses as the signed-in user.
            raise ValueError("FS_CORS_ORIGINS must list exact origins; '*' is not accepted")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
