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
    {
        "mealth_local_password",
        "mealth_local_app_password",
        "mealth_local_worker_password",
        "mealth_local_access_key",
        "mealth_local_secret_key",
        "mealth_local_token_secret_change_me_0123456789abcdef",
        "mealth_local_pepper_change_me_0123456789abcdef0123",
    }
)


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class OtpProvider(StrEnum):
    # Logs codes to the API console. Only allowed in the local and test environments.
    DEVELOPMENT = "development"
    # POSTs signed delivery requests to an HTTPS endpoint (SMS/email gateway service).
    WEBHOOK = "webhook"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MEALTH_",
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        # An empty value in .env (e.g. MEALTH_OTP_WEBHOOK_URL=) means "not set".
        env_ignore_empty=True,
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
    # Behind PgBouncer in transaction-pooling mode, server-side prepared statements
    # must be disabled. Row-level security context is transaction-local either way.
    database_disable_prepared_statements: bool = False
    # Readiness fails unless the API connects as a role that row-level security
    # applies to (not superuser, not BYPASSRLS, owns no tables). Only switch this off
    # for maintenance tooling that deliberately connects as the owner.
    database_require_restricted_role: bool = True

    object_storage_endpoint_url: HttpUrl | None = None
    object_storage_region: str = "us-east-1"
    object_storage_bucket: str = Field(min_length=3, max_length=63)
    object_storage_access_key_id: SecretStr
    object_storage_secret_access_key: SecretStr
    object_storage_force_path_style: bool = True
    # Host that devices use for signed upload/download URLs, when it differs from the
    # endpoint the API itself uses (e.g. http://10.0.2.2:8333 for the Android emulator).
    object_storage_public_endpoint_url: HttpUrl | None = None

    # --- Medical Vault --------------------------------------------------------------
    vault_max_upload_bytes: int = Field(default=50 * 1024 * 1024, ge=1024, le=512 * 1024 * 1024)
    # Files above this size are uploaded in parts (resumable, retried part by part).
    vault_multipart_threshold_bytes: int = Field(default=8 * 1024 * 1024, ge=5 * 1024 * 1024)
    vault_part_size_bytes: int = Field(default=8 * 1024 * 1024, ge=5 * 1024 * 1024)
    vault_upload_url_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    vault_download_url_ttl_seconds: int = Field(default=300, ge=30, le=900)
    # Deleted documents can be restored for this long, then they are purged.
    vault_deleted_retention_days: int = Field(default=30, ge=0, le=365)
    vault_max_pages: int = Field(default=60, ge=1, le=500)

    # Background workers connect as a separate restricted role (mealth_worker).
    worker_database_url: PostgresDsn | None = None

    readiness_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    # --- Authentication -------------------------------------------------------------
    # Signs access tokens (HS256). At least 32 random characters; rotate by deploying a
    # new value in auth_token_secret and the previous one in auth_token_previous_secret.
    auth_token_secret: SecretStr = Field(min_length=32)
    auth_token_previous_secret: SecretStr | None = None
    # Keyed hash (HMAC) pepper for OTP codes, recovery codes, contact identifiers and IPs.
    # Changing it invalidates identifier lookups; see docs/security/SECURITY_AND_PRIVACY.md.
    auth_pepper: SecretStr = Field(min_length=32)
    auth_issuer: str = "mealth-api"
    access_token_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_token_ttl_days: int = Field(default=60, ge=1, le=365)
    recent_auth_window_seconds: int = Field(default=900, ge=60, le=86_400)

    otp_provider: OtpProvider = OtpProvider.DEVELOPMENT
    otp_webhook_url: HttpUrl | None = None
    otp_webhook_secret: SecretStr | None = None
    otp_code_length: int = Field(default=6, ge=6, le=8)
    otp_ttl_seconds: int = Field(default=600, ge=60, le=1800)
    otp_max_attempts: int = Field(default=5, ge=1, le=10)
    otp_resend_cooldown_seconds: int = Field(default=30, ge=10, le=600)
    otp_max_requests_per_identifier_per_hour: int = Field(default=5, ge=1)
    otp_max_requests_per_ip_per_hour: int = Field(default=30, ge=1)
    otp_max_failed_verifications_per_hour: int = Field(default=10, ge=1)
    recovery_max_attempts_per_hour: int = Field(default=5, ge=1)
    invitation_ttl_days: int = Field(default=7, ge=1, le=30)
    # Region used to interpret phone numbers entered without a country code.
    default_phone_region: str = Field(default="IN", min_length=2, max_length=2)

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

    @model_validator(mode="after")
    def _validate_otp_provider(self) -> Self:
        if self.otp_provider is OtpProvider.WEBHOOK:
            if self.otp_webhook_url is None or self.otp_webhook_secret is None:
                raise ValueError(
                    "the webhook OTP provider needs otp_webhook_url and otp_webhook_secret"
                )
            if self.otp_webhook_url.scheme != "https" and self.is_deployed:
                raise ValueError("otp_webhook_url must use https")
        return self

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
            self.auth_token_secret.get_secret_value(),
            self.auth_pepper.get_secret_value(),
            (self.worker_database_url.hosts()[0].get("password") or "")
            if self.worker_database_url
            else "",
        } - {""}
        if secrets & _DEVELOPMENT_ONLY_SECRETS:
            problems.append("development-only credentials are not allowed")
        if (
            self.object_storage_endpoint_url is not None
            and self.object_storage_endpoint_url.scheme != "https"
        ):
            problems.append("object storage endpoint must use https")
        if (
            self.object_storage_public_endpoint_url is not None
            and self.object_storage_public_endpoint_url.scheme != "https"
        ):
            problems.append("public object storage endpoint must use https")
        if self.otp_provider is OtpProvider.DEVELOPMENT:
            problems.append("the development OTP provider is not allowed")
        if not self.database_require_restricted_role:
            problems.append("database_require_restricted_role must stay enabled")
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
