"""Authentication dependencies: who is calling, and the database context that follows.

``CurrentAuth`` validates the bearer access token, then checks the session row on every
request, so revoking a session (logout, device removal, refresh-token reuse, account
recovery) takes effect immediately rather than when the access token expires. It also
sets the row-level security identity for the request's database session.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request, status
from sqlalchemy import select, update

from app.api.deps import DbSession, Resources
from app.core.config import Settings
from app.core.database import set_rls_user
from app.core.errors import ApiError
from app.core.security import InvalidAccessTokenError, decode_access_token, keyed_hash
from app.modules.auth.models import AuthSession, User, UserStatus

# last_active_at is a coarse signal for the device list; writing it on every request
# would turn every read into a write.
LAST_ACTIVE_RESOLUTION = timedelta(minutes=5)

_BEARER = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True, slots=True)
class AuthContext:
    user_id: uuid.UUID
    session_id: uuid.UUID
    auth_time: datetime
    ip_hash: str | None


def client_ip_hash(request: Request, settings: Settings) -> str | None:
    """A keyed hash of the client address: enough for rate limits, useless if leaked.

    Behind a reverse proxy, run uvicorn with ``--proxy-headers`` and a restricted
    ``--forwarded-allow-ips`` so ``request.client`` is the real client.
    """
    host = request.client.host if request.client else None
    if not host:
        return None
    return keyed_hash(settings.auth_pepper.get_secret_value(), "ip", host)


def _unauthenticated(code: str, message: str) -> ApiError:
    return ApiError(status.HTTP_401_UNAUTHORIZED, code, message, headers=_BEARER)


def _token_secrets(settings: Settings) -> list[str]:
    secrets = [settings.auth_token_secret.get_secret_value()]
    if settings.auth_token_previous_secret is not None:
        secrets.append(settings.auth_token_previous_secret.get_secret_value())
    return secrets


async def get_current_auth(
    request: Request, resources: Resources, session: DbSession
) -> AuthContext:
    settings = resources.settings
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthenticated("unauthenticated", "Sign in to continue.")
    try:
        claims = decode_access_token(
            token.strip(), secrets_to_try=_token_secrets(settings), issuer=settings.auth_issuer
        )
    except InvalidAccessTokenError:
        raise _unauthenticated("invalid_token", "Your sign-in has expired.") from None

    row = (
        await session.execute(
            select(AuthSession.last_active_at, AuthSession.authenticated_at)
            .join(User, User.id == AuthSession.user_id)
            .where(
                AuthSession.id == claims.session_id,
                AuthSession.user_id == claims.user_id,
                AuthSession.revoked_at.is_(None),
                User.status == UserStatus.ACTIVE.value,
            )
        )
    ).one_or_none()
    if row is None:
        raise _unauthenticated("session_revoked", "This device has been signed out.")

    now = datetime.now(UTC)
    if now - row.last_active_at > LAST_ACTIVE_RESOLUTION:
        await session.execute(
            update(AuthSession)
            .where(AuthSession.id == claims.session_id)
            .values(last_active_at=now)
        )
    await set_rls_user(session, claims.user_id)
    return AuthContext(
        user_id=claims.user_id,
        session_id=claims.session_id,
        auth_time=row.authenticated_at,
        ip_hash=client_ip_hash(request, settings),
    )


CurrentAuth = Annotated[AuthContext, Depends(get_current_auth)]
