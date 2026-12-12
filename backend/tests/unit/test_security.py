"""Security primitives, identifiers, permissions and OTP delivery adapters."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import jwt
import pytest

from app.core.config import Environment
from app.core.security import (
    InvalidAccessTokenError,
    decode_access_token,
    generate_numeric_code,
    generate_recovery_code,
    hash_refresh_token,
    issue_access_token,
    keyed_hash,
    normalize_recovery_code,
)
from app.integrations.otp import (
    DevelopmentOtpSender,
    OtpDeliveryError,
    OtpMessage,
    WebhookOtpSender,
    build_otp_sender,
)
from app.modules.auth.identifiers import IdentifierKind, InvalidIdentifierError, parse_identifier
from app.modules.families.permissions import (
    ROLE_PERMISSIONS,
    FamilyRole,
    Permission,
    can_manage,
    has_permission,
)
from tests.conftest import make_settings

SECRET = "s" * 40
OTHER = "o" * 40


def _token(**overrides: Any) -> str:
    now = datetime.now(UTC)
    token, _ = issue_access_token(
        secret=overrides.pop("secret", SECRET),
        issuer=overrides.pop("issuer", "mealth-api"),
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        auth_time=now,
        ttl_seconds=overrides.pop("ttl", 900),
        now=overrides.pop("now", now),
    )
    return token


def test_access_token_round_trip() -> None:
    claims = decode_access_token(_token(), secrets_to_try=[SECRET], issuer="mealth-api")
    assert claims.expires_at > datetime.now(UTC)


def test_previous_secret_still_verifies_during_rotation() -> None:
    token = _token(secret=OTHER)
    assert decode_access_token(token, secrets_to_try=[SECRET, OTHER], issuer="mealth-api")
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, secrets_to_try=[SECRET], issuer="mealth-api")


@pytest.mark.parametrize(
    "token",
    [
        _token(now=datetime.now(UTC) - timedelta(hours=1), ttl=60),
        _token(issuer="someone-else"),
        jwt.encode({"sub": "x"}, SECRET, algorithm="HS256"),
        jwt.encode(
            {
                "iss": "mealth-api",
                "aud": "mealth-app",
                "sub": str(uuid.uuid4()),
                "sid": str(uuid.uuid4()),
                "typ": "refresh",
                "iat": 1,
                "exp": 9_999_999_999,
            },
            SECRET,
            algorithm="HS256",
        ),
        "not.a.token",
    ],
)
def test_invalid_access_tokens_are_rejected(token: str) -> None:
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, secrets_to_try=[SECRET], issuer="mealth-api")


def test_none_algorithm_is_rejected() -> None:
    unsigned = jwt.encode({"sub": "x", "typ": "access"}, key=None, algorithm="none")
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(unsigned, secrets_to_try=[SECRET], issuer="mealth-api")


def test_keyed_hash_depends_on_pepper_and_purpose() -> None:
    base = keyed_hash("pepper-a", "otp", "123456")
    assert base != keyed_hash("pepper-b", "otp", "123456")
    assert base != keyed_hash("pepper-a", "recovery", "123456")
    assert base == keyed_hash("pepper-a", "otp", "123456")


def test_generated_secrets_have_expected_shape() -> None:
    codes = {generate_numeric_code(6) for _ in range(200)}
    assert all(len(c) == 6 and c.isdigit() for c in codes)
    assert len(codes) > 150
    recovery = generate_recovery_code()
    assert len(recovery) == 14
    assert recovery.count("-") == 2
    assert normalize_recovery_code(recovery.lower()) == recovery.replace("-", "")
    assert len(hash_refresh_token("t")) == 64


@pytest.mark.parametrize(
    ("raw", "kind", "normalized"),
    [
        (" Asha@Example.COM ", IdentifierKind.EMAIL, "asha@example.com"),
        ("098765 43210", IdentifierKind.PHONE, "+919876543210"),
        ("+1 (650) 253-0000", IdentifierKind.PHONE, "+16502530000"),
    ],
)
def test_identifiers_are_normalized(raw: str, kind: IdentifierKind, normalized: str) -> None:
    identifier = parse_identifier(raw, default_region="IN")
    assert identifier.kind is kind
    assert identifier.normalized == normalized
    assert normalized not in identifier.masked


@pytest.mark.parametrize("raw", ["", "abc", "a@", "+91 123", "x" * 300])
def test_invalid_identifiers_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidIdentifierError):
        parse_identifier(raw, default_region="IN")


# --- permissions ---------------------------------------------------------------------


def test_permission_matrix() -> None:
    assert ROLE_PERMISSIONS[FamilyRole.OWNER] == frozenset(Permission)
    assert not has_permission(FamilyRole.ADMIN, Permission.FAMILY_TRANSFER_OWNERSHIP)
    assert has_permission(FamilyRole.ADMIN, Permission.ACCESS_MANAGE)
    for role in (FamilyRole.CAREGIVER, FamilyRole.MEMBER):
        for permission in (
            Permission.FAMILY_UPDATE,
            Permission.MEMBERS_MANAGE,
            Permission.INVITATIONS_MANAGE,
            Permission.ACCESS_MANAGE,
            Permission.AUDIT_READ,
            Permission.RECORDS_DELETE,
            Permission.RECORDS_SHARE,
        ):
            assert not has_permission(role, permission), (role, permission)
        assert has_permission(role, Permission.RECORDS_UPLOAD)


def test_nobody_can_grant_ownership_and_admins_cannot_grant_admin() -> None:
    for role in FamilyRole:
        assert not can_manage(role, FamilyRole.OWNER)
    assert can_manage(FamilyRole.OWNER, FamilyRole.ADMIN)
    assert not can_manage(FamilyRole.ADMIN, FamilyRole.ADMIN)
    assert can_manage(FamilyRole.ADMIN, FamilyRole.CAREGIVER)
    assert not can_manage(FamilyRole.MEMBER, FamilyRole.MEMBER)


# --- OTP delivery --------------------------------------------------------------------


MESSAGE = OtpMessage("phone", "+919876543210", "123456", "sign_in", 600)


@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
def test_development_sender_refuses_deployed_environments(environment: Environment) -> None:
    with pytest.raises(RuntimeError):
        DevelopmentOtpSender(environment)


def test_build_sender_uses_development_adapter_locally() -> None:
    assert isinstance(build_otp_sender(make_settings()), DevelopmentOtpSender)


async def test_webhook_sender_signs_the_body(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured["body"] = request.content.decode()
        captured["signature"] = request.headers["X-Mealth-Signature"]
        return httpx2.Response(202)

    real_client = httpx2.AsyncClient

    def client_factory(**kwargs: Any) -> httpx2.AsyncClient:
        return real_client(transport=httpx2.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx2, "AsyncClient", client_factory)
    await WebhookOtpSender("https://relay.example/send", "hook-secret").send(MESSAGE)

    timestamp, signature = (part.split("=", 1)[1] for part in captured["signature"].split(","))
    expected = hmac.new(
        b"hook-secret", f"{timestamp}.{captured['body']}".encode(), hashlib.sha256
    ).hexdigest()
    assert hmac.compare_digest(signature, expected)
    assert json.loads(captured["body"])["code"] == "123456"


async def test_webhook_failures_never_include_the_code(monkeypatch: pytest.MonkeyPatch) -> None:
    real_client = httpx2.AsyncClient

    def client_factory(**kwargs: Any) -> httpx2.AsyncClient:
        transport = httpx2.MockTransport(lambda _: httpx2.Response(500))
        return real_client(transport=transport, **kwargs)

    monkeypatch.setattr(httpx2, "AsyncClient", client_factory)
    with pytest.raises(OtpDeliveryError) as raised:
        await WebhookOtpSender("https://relay.example/send", "hook-secret").send(MESSAGE)
    assert "123456" not in str(raised.value)
