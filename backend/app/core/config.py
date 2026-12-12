"""Application configuration loaded from environment variables.

All settings use the ``MEALTH_`` prefix. Settings are validated at startup so that a
misconfigured deployment fails fast instead of serving traffic in an unsafe state.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Self

from pydantic import Field, HttpUrl, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Credentials that only ever exist in local development. They are rejected outside of
# the ``local`` and ``test`` environments so they can never reach a shared deployment.
_DEVELOPMENT_ONLY_SECRETS = frozenset(
    {"mealth_local_password", "mealth_local_access_key", "mealth_local_secret_key"}
)


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MEALTH_",
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_name: str = "Mealth API"
    app_version: str = "0.1.0"
    environment: Environment = Environment.LOCAL
    debug: bool = False

    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.JSON

    # Comma-separated list of allowed browser origins. Empty means CORS is disabled.
    # The Android app does not need CORS; this only matters for future web clients.
    cors_allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    database_url: PostgresDsn
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=5, ge=0, le=100)
    database_pool_timeout_seconds: float = Field(default=10.0, gt=0)
    database_statement_timeout_ms: int = Field(default=15_000, ge=0)

    object_storage_endpoint_url: HttpUrl | None = None
    object_storage_region: str = "us-east-1"
    object_storage_bucket: str = Field(min_length=3, max_length=63)
    object_storage_access_key_id: SecretStr
    object_storage_secret_access_key: SecretStr
    object_storage_force_path_style: bool = True

    readiness_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"unsupported log level: {value}")
        return level

    @field_validator("database_url")
    @classmethod
    def _require_psycopg_driver(cls, value: PostgresDsn) -> PostgresDsn:
        if value.scheme != "postgresql+psycopg":
            raise ValueError("database_url must use the 'postgresql+psycopg' scheme")
        return value

    @property
    def is_deployed(self) -> bool:
        return self.environment in {Environment.STAGING, Environment.PRODUCTION}

    @model_validator(mode="after")
    def _enforce_deployment_safety(self) -> Self:
        if not self.is_deployed:
            return self
        problems: list[str] = []
        if self.debug:
            problems.append("debug must be disabled")
        if "*" in self.cors_allowed_origins:
            problems.append("wildcard CORS origins are not allowed")
        if any(not origin.startswith("https://") for origin in self.cors_allowed_origins):
            problems.append("CORS origins must use https")
        secrets = {
            self.database_url.hosts()[0].get("password") or "",
            self.object_storage_access_key_id.get_secret_value(),
            self.object_storage_secret_access_key.get_secret_value(),
        }
        if secrets & _DEVELOPMENT_ONLY_SECRETS:
            problems.append("development-only credentials are not allowed")
        if (
            self.object_storage_endpoint_url is not None
            and self.object_storage_endpoint_url.scheme != "https"
        ):
            problems.append("object storage endpoint must use https")
        if problems:
            raise ValueError(
                f"unsafe configuration for {self.environment.value}: " + "; ".join(problems)
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings, loading them on first use."""
    # Required values (database URL, storage credentials) come from the environment.
    return Settings()
