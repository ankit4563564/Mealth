"""Sign-in with one-time codes, session tokens and account recovery.

Secrets at rest
---------------
* Contact identifiers: keyed hash (lookup) + masked form (display). Never plaintext.
* OTP codes: keyed hash bound to the challenge ID.
* Refresh tokens: SHA-256 of 256 random bits. Recovery codes: keyed hash.

Failure paths that must survive the request's rollback (attempt counters, rate-limit
events, reuse revocations) commit explicitly before raising.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, ErrorDetail
from app.core.security import (
    constant_time_equals,
    generate_numeric_code,
    generate_refresh_token,
    hash_refresh_token,
    issue_access_token,
    keyed_hash,
    normalize_recovery_code,
)
from app.core.state import AppResources
from app.integrations.otp import OtpDeliveryError, OtpMessage
from app.modules.audit import service as audit
from app.modules.audit.service import AuditAction
from app.modules.auth.identifiers import Identifier, InvalidIdentifierError, parse_identifier
from app.modules.auth.models import (
    AuthRateEvent,
    AuthSession,
    OtpChallenge,
    RecoveryCode,
    RefreshToken,
    User,
    UserIdentity,
    UserStatus,
)
from app.modules.auth.schemas import (
    DeviceInfo,
    OtpRequestResponse,
    SignInResponse,
    TokenPair,
)

HOUR = timedelta(hours=1)


class RateAction:
    OTP_REQUEST_IDENTIFIER = "otp_request_identifier"
    OTP_REQUEST_IP = "otp_request_ip"
    OTP_VERIFY_FAILED = "otp_verify_failed"
    RECOVERY_FAILED = "recovery_failed"
    RECOVERY_FAILED_IP = "recovery_failed_ip"


class RevokeReason:
    LOGOUT = "logout"
    USER_REVOKED = "user_revoked"
    REFRESH_TOKEN_REUSE = "refresh_token_reuse"  # noqa: S105  # not a secret
    ACCOUNT_RECOVERY = "account_recovery"


def _pepper(resources: AppResources) -> str:
    return resources.settings.auth_pepper.get_secret_value()


def _code_hash(pepper: str, challenge_id: uuid.UUID, code: str) -> str:
    return keyed_hash(pepper, "otp", f"{challenge_id}:{code}")


def recovery_code_hash(pepper: str, user_id: uuid.UUID, code: str) -> str:
    return keyed_hash(pepper, "recovery", f"{user_id}:{normalize_recovery_code(code)}")


def _rate_limited(message: str, retry_after: int) -> ApiError:
    return ApiError(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "rate_limited",
        message,
        headers={"Retry-After": str(max(1, retry_after))},
    )


def _parse(raw: str, resources: AppResources) -> Identifier:
    try:
        return parse_identifier(raw, default_region=resources.settings.default_phone_region)
    except InvalidIdentifierError as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_identifier",
            str(exc),
            [ErrorDetail(field="identifier", message=str(exc))],
        ) from None


async def _lock(session: AsyncSession, key: str) -> None:
    """Serialize concurrent work on one identifier for the rest of the transaction."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
    )


async def _recent_count(
    session: AsyncSession, action: str, key_hash: str, now: datetime
) -> tuple[int, datetime | None]:
    row = (
        await session.execute(
            select(func.count(), func.min(AuthRateEvent.created_at)).where(
                AuthRateEvent.action == action,
                AuthRateEvent.key_hash == key_hash,
                AuthRateEvent.created_at > now - HOUR,
            )
        )
    ).one()
    return int(row[0]), row[1]


def _retry_after(oldest: datetime | None, now: datetime) -> int:
    if oldest is None:
        return int(HOUR.total_seconds())
    return int((oldest + HOUR - now).total_seconds()) + 1


async def _add_rate_event(session: AsyncSession, action: str, key_hash: str) -> None:
    session.add(AuthRateEvent(action=action, key_hash=key_hash))
    await session.flush()


# --- one-time codes ------------------------------------------------------------------


async def request_otp(
    session: AsyncSession, resources: AppResources, raw_identifier: str, ip_hash: str | None
) -> OtpRequestResponse:
    """Send a sign-in code. The response is the same whether or not an account exists."""
    settings = resources.settings
    pepper = _pepper(resources)
    identifier = _parse(raw_identifier, resources)
    lookup = identifier.lookup_hash(pepper)
    now = datetime.now(UTC)
    await _lock(session, f"otp:{lookup}")

    latest = (
        await session.execute(
            select(OtpChallenge.created_at)
            .where(OtpChallenge.lookup_hash == lookup)
            .order_by(OtpChallenge.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    cooldown = timedelta(seconds=settings.otp_resend_cooldown_seconds)
    if latest is not None and now - latest < cooldown:
        raise _rate_limited(
            "Please wait before requesting another code.",
            int((latest + cooldown - now).total_seconds()) + 1,
        )

    count, oldest = await _recent_count(session, RateAction.OTP_REQUEST_IDENTIFIER, lookup, now)
    if count >= settings.otp_max_requests_per_identifier_per_hour:
        await audit.record_detached(
            resources.session_factory,
            AuditAction.OTP_RATE_LIMITED,
            outcome="denied",
            ip_hash=ip_hash,
            details={"scope": "identifier", "channel": identifier.kind.value},
        )
        raise _rate_limited("Too many codes requested. Try again later.", _retry_after(oldest, now))
    if ip_hash is not None:
        ip_count, ip_oldest = await _recent_count(session, RateAction.OTP_REQUEST_IP, ip_hash, now)
        if ip_count >= settings.otp_max_requests_per_ip_per_hour:
            await audit.record_detached(
                resources.session_factory,
                AuditAction.OTP_RATE_LIMITED,
                outcome="denied",
                ip_hash=ip_hash,
                details={"scope": "ip"},
            )
            raise _rate_limited(
                "Too many codes requested. Try again later.", _retry_after(ip_oldest, now)
            )

    # A new code replaces any earlier one for this identifier.
    await session.execute(
        update(OtpChallenge)
        .where(
            OtpChallenge.lookup_hash == lookup,
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )
    challenge_id = uuid.uuid4()
    code = generate_numeric_code(settings.otp_code_length)
    session.add(
        OtpChallenge(
            id=challenge_id,
            lookup_hash=lookup,
            kind=identifier.kind.value,
            masked=identifier.masked,
            code_hash=_code_hash(pepper, challenge_id, code),
            max_attempts=settings.otp_max_attempts,
            expires_at=now + timedelta(seconds=settings.otp_ttl_seconds),
            ip_hash=ip_hash,
            created_at=now,
        )
    )
    await _add_rate_event(session, RateAction.OTP_REQUEST_IDENTIFIER, lookup)
    if ip_hash is not None:
        await _add_rate_event(session, RateAction.OTP_REQUEST_IP, ip_hash)

    try:
        await resources.otp_sender.send(
            OtpMessage(
                channel=identifier.kind.value,
                destination=identifier.normalized,
                code=code,
                purpose="sign_in",
                expires_in_seconds=settings.otp_ttl_seconds,
            )
        )
    except OtpDeliveryError:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "otp_delivery_failed",
            "We could not send a code right now. Please try again shortly.",
        ) from None
    await audit.record(
        session,
        AuditAction.OTP_REQUESTED,
        ip_hash=ip_hash,
        target_type="otp_challenge",
        target_id=challenge_id,
        details={"channel": identifier.kind.value},
    )
    return OtpRequestResponse(
        challenge_id=challenge_id,
        channel=identifier.kind.value,
        destination_masked=identifier.masked,
        expires_in_seconds=settings.otp_ttl_seconds,
        resend_available_in_seconds=settings.otp_resend_cooldown_seconds,
    )


def _invalid_code(remaining: int | None = None) -> ApiError:
    details = (
        [ErrorDetail(field="code", message=f"{remaining} attempts remaining", type="attempts")]
        if remaining is not None
        else []
    )
    return ApiError(
        status.HTTP_400_BAD_REQUEST, "otp_invalid", "That code is not correct.", details
    )


async def verify_otp(
    session: AsyncSession,
    resources: AppResources,
    *,
    challenge_id: uuid.UUID,
    code: str,
    device: DeviceInfo,
    ip_hash: str | None,
) -> SignInResponse:
    settings = resources.settings
    pepper = _pepper(resources)
    now = datetime.now(UTC)

    challenge = (
        await session.execute(
            select(OtpChallenge).where(OtpChallenge.id == challenge_id).with_for_update()
        )
    ).scalar_one_or_none()
    if challenge is None or challenge.consumed_at or challenge.invalidated_at:
        raise ApiError(
            status.HTTP_400_BAD_REQUEST,
            "otp_invalid",
            "This code is no longer valid. Request a new one.",
        )
    await _lock(session, f"otp:{challenge.lookup_hash}")

    failures, oldest = await _recent_count(
        session, RateAction.OTP_VERIFY_FAILED, challenge.lookup_hash, now
    )
    if failures >= settings.otp_max_failed_verifications_per_hour:
        raise _rate_limited("Too many incorrect codes. Try again later.", _retry_after(oldest, now))
    if challenge.expires_at <= now:
        raise ApiError(
            status.HTTP_400_BAD_REQUEST, "otp_expired", "This code has expired. Request a new one."
        )

    expected = _code_hash(pepper, challenge.id, code)
    if not constant_time_equals(expected, challenge.code_hash):
        challenge.attempts += 1
        if challenge.attempts >= challenge.max_attempts:
            challenge.invalidated_at = now
        await _add_rate_event(session, RateAction.OTP_VERIFY_FAILED, challenge.lookup_hash)
        remaining = challenge.max_attempts - challenge.attempts
        await session.commit()
        await audit.record_detached(
            resources.session_factory,
            AuditAction.LOGIN_FAILED,
            ip_hash=ip_hash,
            target_type="otp_challenge",
            target_id=challenge.id,
            details={"reason": "wrong_code", "attempt": challenge.attempts},
        )
        if remaining <= 0:
            raise ApiError(
                status.HTTP_400_BAD_REQUEST,
                "otp_attempts_exceeded",
                "Too many incorrect attempts. Request a new code.",
            )
        raise _invalid_code(remaining)

    challenge.consumed_at = now
    identity = (
        await session.execute(
            select(UserIdentity).where(UserIdentity.lookup_hash == challenge.lookup_hash)
        )
    ).scalar_one_or_none()
    is_new = identity is None
    if identity is None:
        user = User()
        session.add(user)
        await session.flush()
        session.add(
            UserIdentity(
                user_id=user.id,
                kind=challenge.kind,
                lookup_hash=challenge.lookup_hash,
                masked=challenge.masked,
                verified_at=now,
            )
        )
    else:
        user = await session.get_one(User, identity.user_id)
        identity.verified_at = now
    if user.status != UserStatus.ACTIVE.value:
        await session.commit()  # the code is spent either way
        raise ApiError(
            status.HTTP_403_FORBIDDEN, "account_unavailable", "This account is not active."
        )

    tokens = await start_session(session, resources, user.id, device, now)
    await audit.record(
        session,
        AuditAction.LOGIN,
        actor_user_id=user.id,
        ip_hash=ip_hash,
        target_type="session",
        target_id=tokens.session_id,
        details={"method": "otp", "channel": challenge.kind, "new_user": is_new},
    )
    return SignInResponse(
        **tokens.model_dump(),
        user_id=user.id,
        is_new_user=is_new,
        needs_profile=user.display_name is None,
    )


# --- sessions and tokens -------------------------------------------------------------


async def _issue_tokens(
    session: AsyncSession,
    resources: AppResources,
    auth_session: AuthSession,
    now: datetime,
) -> TokenPair:
    settings = resources.settings
    refresh = generate_refresh_token()
    refresh_expires = now + timedelta(days=settings.refresh_token_ttl_days)
    session.add(
        RefreshToken(
            session_id=auth_session.id,
            token_hash=hash_refresh_token(refresh),
            expires_at=refresh_expires,
            created_at=now,
        )
    )
    await session.flush()
    access, access_expires = issue_access_token(
        secret=settings.auth_token_secret.get_secret_value(),
        issuer=settings.auth_issuer,
        user_id=auth_session.user_id,
        session_id=auth_session.id,
        auth_time=auth_session.authenticated_at,
        ttl_seconds=settings.access_token_ttl_seconds,
        now=now,
    )
    return TokenPair(
        access_token=access,
        access_token_expires_at=access_expires,
        refresh_token=refresh,
        refresh_token_expires_at=refresh_expires,
        session_id=auth_session.id,
    )


async def start_session(
    session: AsyncSession,
    resources: AppResources,
    user_id: uuid.UUID,
    device: DeviceInfo,
    now: datetime,
) -> TokenPair:
    auth_session = AuthSession(
        user_id=user_id,
        device_name=device.device_name,
        platform=device.platform,
        app_version=device.app_version,
        authenticated_at=now,
        last_active_at=now,
    )
    session.add(auth_session)
    await session.flush()
    return await _issue_tokens(session, resources, auth_session, now)


def _invalid_refresh() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED,
        "invalid_refresh_token",
        "Your sign-in has expired. Please sign in again.",
    )


async def refresh_tokens(
    session: AsyncSession, resources: AppResources, refresh_token: str, ip_hash: str | None
) -> TokenPair:
    """Rotate: each refresh token works once. Presenting a spent one revokes the session,
    because either the client or an attacker holds a copy that should not exist."""
    now = datetime.now(UTC)
    row = (
        await session.execute(
            select(RefreshToken, AuthSession)
            .join(AuthSession, AuthSession.id == RefreshToken.session_id)
            .where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
            .with_for_update(of=RefreshToken)
        )
    ).one_or_none()
    if row is None:
        raise _invalid_refresh()
    token, auth_session = row
    if auth_session.revoked_at is not None:
        raise _invalid_refresh()
    if token.used_at is not None:
        await revoke_sessions(session, [auth_session.id], RevokeReason.REFRESH_TOKEN_REUSE, now=now)
        await session.commit()
        await audit.record_detached(
            resources.session_factory,
            AuditAction.TOKEN_REFRESH_REUSE,
            outcome="denied",
            actor_user_id=auth_session.user_id,
            ip_hash=ip_hash,
            target_type="session",
            target_id=auth_session.id,
        )
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "refresh_token_reused",
            "For your security this device was signed out. Please sign in again.",
        )
    if token.expires_at <= now:
        raise _invalid_refresh()
    user_status = await session.scalar(select(User.status).where(User.id == auth_session.user_id))
    if user_status != UserStatus.ACTIVE.value:
        raise _invalid_refresh()

    token.used_at = now
    auth_session.last_active_at = now
    return await _issue_tokens(session, resources, auth_session, now)


async def revoke_sessions(
    session: AsyncSession,
    session_ids: list[uuid.UUID],
    reason: str,
    *,
    now: datetime | None = None,
) -> int:
    if not session_ids:
        return 0
    result = await session.execute(
        update(AuthSession)
        .where(AuthSession.id.in_(session_ids), AuthSession.revoked_at.is_(None))
        .values(revoked_at=now or datetime.now(UTC), revoke_reason=reason)
    )
    return int(result.rowcount)  # type: ignore[attr-defined]


async def logout(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, ip_hash: str | None
) -> None:
    await revoke_sessions(session, [session_id], RevokeReason.LOGOUT)
    await audit.record(
        session,
        AuditAction.LOGOUT,
        actor_user_id=user_id,
        ip_hash=ip_hash,
        target_type="session",
        target_id=session_id,
    )


# --- account recovery ----------------------------------------------------------------


async def recover_account(
    session: AsyncSession,
    resources: AppResources,
    *,
    raw_identifier: str,
    recovery_code: str,
    device: DeviceInfo,
    ip_hash: str | None,
) -> SignInResponse:
    """Sign in with a one-time recovery code when the phone or inbox is unavailable.

    Every other session of the account is revoked, since recovery usually means a device
    was lost. The error is identical whether the account or the code is wrong.
    """
    settings = resources.settings
    pepper = _pepper(resources)
    identifier = _parse(raw_identifier, resources)
    lookup = identifier.lookup_hash(pepper)
    now = datetime.now(UTC)
    await _lock(session, f"recovery:{lookup}")

    failures, oldest = await _recent_count(session, RateAction.RECOVERY_FAILED, lookup, now)
    if failures >= settings.recovery_max_attempts_per_hour:
        raise _rate_limited("Too many attempts. Try again later.", _retry_after(oldest, now))
    if ip_hash is not None:
        ip_failures, ip_oldest = await _recent_count(
            session, RateAction.RECOVERY_FAILED_IP, ip_hash, now
        )
        if ip_failures >= settings.recovery_max_attempts_per_hour * 4:
            raise _rate_limited("Too many attempts. Try again later.", _retry_after(ip_oldest, now))

    identity = (
        await session.execute(select(UserIdentity).where(UserIdentity.lookup_hash == lookup))
    ).scalar_one_or_none()
    code_row = None
    if identity is not None:
        code_row = (
            await session.execute(
                select(RecoveryCode)
                .where(
                    RecoveryCode.user_id == identity.user_id,
                    RecoveryCode.code_hash
                    == recovery_code_hash(pepper, identity.user_id, recovery_code),
                    RecoveryCode.used_at.is_(None),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
    user = await session.get(User, identity.user_id) if identity is not None else None
    if code_row is None or user is None or user.status != UserStatus.ACTIVE.value:
        await _add_rate_event(session, RateAction.RECOVERY_FAILED, lookup)
        if ip_hash is not None:
            await _add_rate_event(session, RateAction.RECOVERY_FAILED_IP, ip_hash)
        await session.commit()
        await audit.record_detached(
            resources.session_factory,
            AuditAction.RECOVERY_FAILED,
            ip_hash=ip_hash,
            details={"channel": identifier.kind.value},
        )
        raise ApiError(
            status.HTTP_400_BAD_REQUEST,
            "invalid_recovery",
            "That recovery code is not valid for this account.",
        )

    code_row.used_at = now
    active = (
        await session.execute(
            select(AuthSession.id).where(
                AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
            )
        )
    ).scalars()
    revoked = await revoke_sessions(session, list(active), RevokeReason.ACCOUNT_RECOVERY, now=now)
    tokens = await start_session(session, resources, user.id, device, now)
    remaining = await session.scalar(
        select(func.count()).where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None))
    )
    await audit.record(
        session,
        AuditAction.RECOVERY_USED,
        actor_user_id=user.id,
        ip_hash=ip_hash,
        target_type="session",
        target_id=tokens.session_id,
        details={"sessions_revoked": revoked, "codes_remaining": int(remaining or 0)},
    )
    return SignInResponse(
        **tokens.model_dump(),
        user_id=user.id,
        is_new_user=False,
        needs_profile=user.display_name is None,
    )
