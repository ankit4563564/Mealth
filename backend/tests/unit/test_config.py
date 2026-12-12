from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Environment
from tests.conftest import make_settings

SAFE_DEPLOYED = {
    "database_url": "postgresql+psycopg://mealth:strong-secret@db.internal:5432/mealth",
    "object_storage_endpoint_url": "https://storage.example.com",
    "object_storage_access_key_id": "real-access-key",
    "object_storage_secret_access_key": "real-secret-key",
    "auth_token_secret": "a-real-deployment-token-secret-0123456789abcdef",
    "auth_pepper": "a-real-deployment-pepper-0123456789abcdefghij",
    "otp_provider": "webhook",
    "otp_webhook_url": "https://otp-relay.internal.example/send",
    "otp_webhook_secret": "webhook-signing-secret-0123456789",
}


def test_cors_origins_are_parsed_from_comma_separated_string() -> None:
    settings = make_settings(cors_allowed_origins="https://a.example, https://b.example ,")
    assert settings.cors_allowed_origins == ["https://a.example", "https://b.example"]


def test_log_level_is_normalised_and_validated() -> None:
    assert make_settings(log_level="debug").log_level == "DEBUG"
    with pytest.raises(ValidationError):
        make_settings(log_level="verbose")


def test_database_url_must_use_psycopg_driver() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+psycopg"):
        make_settings(database_url="postgresql://user:pass@localhost/db")


def test_safe_production_configuration_is_accepted() -> None:
    settings = make_settings(environment=Environment.PRODUCTION, **SAFE_DEPLOYED)
    assert settings.is_deployed


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        ({"debug": True}, "debug must be disabled"),
        ({"cors_allowed_origins": "*"}, "wildcard CORS"),
        ({"cors_allowed_origins": "http://app.example"}, "must use https"),
        ({"object_storage_secret_access_key": "mealth_local_secret_key"}, "development-only"),
        (
            {
                "database_url": (
                    "postgresql+psycopg://mealth:mealth_local_password@db.internal/mealth"
                )
            },
            "development-only",
        ),
        ({"object_storage_endpoint_url": "http://storage.example.com"}, "must use https"),
        (
            {"auth_token_secret": "mealth_local_token_secret_change_me_0123456789abcdef"},
            "development-only",
        ),
        ({"auth_pepper": "mealth_local_pepper_change_me_0123456789abcdef0123"}, "development-only"),
        ({"otp_provider": "development"}, "development OTP provider"),
        ({"otp_webhook_url": "http://otp-relay.internal.example/send"}, "must use https"),
        ({"database_require_restricted_role": False}, "restricted_role"),
    ],
)
@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
def test_unsafe_deployed_configuration_is_rejected(
    environment: Environment, override: dict[str, object], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        make_settings(environment=environment, **{**SAFE_DEPLOYED, **override})


def test_local_environment_allows_development_credentials() -> None:
    settings = make_settings(
        environment=Environment.LOCAL,
        object_storage_secret_access_key="mealth_local_secret_key",
        debug=True,
    )
    assert settings.debug


def test_auth_secrets_are_required_and_long() -> None:
    with pytest.raises(ValidationError, match="auth_token_secret"):
        make_settings(auth_token_secret="short")


def test_webhook_provider_needs_url_and_secret() -> None:
    with pytest.raises(ValidationError, match="otp_webhook_url"):
        make_settings(otp_provider="webhook")
