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

    env: Literal["development", "test", "production"] = "development"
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

    cookie_secure: bool = True
    cors_origins: list[str] = Field(default_factory=list)

    data_dir: Path = Path("./data")
    max_upload_mb: int = 25

    # Rate limits (requests per window)
    login_rate_per_minute: int = 10
    login_failures_before_lockout: int = 5
    lockout_minutes: int = 15
    api_rate_per_minute: int = 1200
    ingest_rate_per_minute: int = 6000

    seed_demo_password: str | None = None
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

    @model_validator(mode="after")
    def _guard_production(self) -> Settings:
        if self.env == "production":
            if self.jwt_secret in _INSECURE_SECRETS or len(self.jwt_secret) < 32:
                raise ValueError("FS_JWT_SECRET must be set to a strong value (>=32 chars) in production")
            if self.redis_url.startswith("memory://"):
                raise ValueError("In-memory Redis is not allowed in production")
            if not self.cookie_secure:
                raise ValueError("FS_COOKIE_SECURE must be true in production")
        if "*" in self.cors_origins:
            # With credentials allowed, a wildcard lets any website read responses as the signed-in user.
            raise ValueError("FS_CORS_ORIGINS must list exact origins; '*' is not accepted")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
