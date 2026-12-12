"""Cryptographic primitives for authentication.

Nothing secret is ever stored in plaintext:

* OTP codes, recovery codes, contact identifiers and IP addresses are stored as keyed
  hashes (HMAC-SHA256 with a server-side pepper). A database leak alone does not allow
  brute-forcing 6-digit codes or reversing phone numbers.
* Refresh tokens are 256-bit random values stored as SHA-256 digests (their entropy makes
  a pepper unnecessary).
* Access tokens are short-lived signed JWTs; the session they reference is checked on
  every request, so revocation is immediate.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

ACCESS_TOKEN_TYPE = "access"  # noqa: S105  # a claim value, not a password
ACCESS_TOKEN_AUDIENCE = "mealth-app"  # noqa: S105  # not a secret
_JWT_ALGORITHM = "HS256"


def keyed_hash(pepper: str, purpose: str, value: str) -> str:
    """HMAC-SHA256 of ``value`` bound to a ``purpose`` so hashes can't be swapped across uses."""
    message = f"{purpose}\x00{value}".encode()
    return hmac.new(pepper.encode(), message, hashlib.sha256).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode(), right.encode())


def generate_numeric_code(length: int) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# Crockford-style alphabet without easily confused characters (0/O, 1/I/L).
_RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_recovery_code() -> str:
    """A 12-character code (~59 bits), displayed as XXXX-XXXX-XXXX."""
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
    return f"{raw[0:4]}-{raw[4:8]}-{raw[8:12]}"


def normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID
    auth_time: datetime
    expires_at: datetime


def issue_access_token(
    *,
    secret: str,
    issuer: str,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    auth_time: datetime,
    ttl_seconds: int,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)
    payload = {
        "iss": issuer,
        "aud": ACCESS_TOKEN_AUDIENCE,
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": ACCESS_TOKEN_TYPE,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "auth_time": int(auth_time.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, secret, algorithm=_JWT_ALGORITHM), expires_at


class InvalidAccessTokenError(Exception):
    pass


def decode_access_token(token: str, *, secrets_to_try: list[str], issuer: str) -> AccessTokenClaims:
    """Verify signature, expiry, issuer, audience and type. Tries the current secret first,
    then the previous one, to allow key rotation without signing everyone out."""
    last_error: Exception | None = None
    for secret in secrets_to_try:
        try:
            payload: dict[str, Any] = jwt.decode(
                token,
                secret,
                algorithms=[_JWT_ALGORITHM],
                audience=ACCESS_TOKEN_AUDIENCE,
                issuer=issuer,
                options={"require": ["exp", "iat", "sub", "sid", "aud", "iss", "typ"]},
            )
        except jwt.InvalidSignatureError as exc:
            last_error = exc
            continue
        except jwt.PyJWTError as exc:
            raise InvalidAccessTokenError(type(exc).__name__) from exc
        if payload.get("typ") != ACCESS_TOKEN_TYPE:
            raise InvalidAccessTokenError("wrong token type")
        try:
            return AccessTokenClaims(
                user_id=uuid.UUID(payload["sub"]),
                session_id=uuid.UUID(payload["sid"]),
                auth_time=datetime.fromtimestamp(int(payload["auth_time"]), tz=UTC),
                expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise InvalidAccessTokenError("malformed claims") from exc
    raise InvalidAccessTokenError(type(last_error).__name__ if last_error else "no secret")


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    visible = local[:1]
    return f"{visible}{'•' * max(len(local) - 1, 2)}@{domain}"


def mask_phone(e164: str) -> str:
    # +919876543210 -> +91 •••••• 3210 (country code and last four digits)
    digits = e164.lstrip("+")
    return f"+{digits[:-10] or digits[:2]} {'•' * 6} {digits[-4:]}"
