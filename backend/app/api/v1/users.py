"""/api/v1/users/me and /api/v1/devices: the signed-in user's profile and sessions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Response, status
from sqlalchemy import delete, func, select

from app.api.auth import CurrentAuth
from app.api.deps import DbSession, Resources
from app.core.errors import ApiError, ErrorResponse
from app.core.security import generate_recovery_code
from app.modules.audit import service as audit
from app.modules.audit.service import AuditAction
from app.modules.auth.models import AuthSession, RecoveryCode, User, UserIdentity
from app.modules.auth.schemas import (
    ActiveFamilyUpdate,
    DeviceOut,
    IdentityOut,
    RecoveryCodesResponse,
    RevokedCount,
    UserOut,
    UserUpdate,
)
from app.modules.auth.service import RevokeReason, recovery_code_hash, revoke_sessions

RECOVERY_CODE_COUNT = 10

users_router = APIRouter(prefix="/users", tags=["users"])
devices_router = APIRouter(prefix="/devices", tags=["devices"])

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {401: {"model": ErrorResponse}}


async def _user_out(session: DbSession, user_id: uuid.UUID) -> UserOut:
    user = await session.get_one(User, user_id)
    identities = (
        await session.execute(
            select(UserIdentity).where(UserIdentity.user_id == user_id).order_by(UserIdentity.kind)
        )
    ).scalars()
    return UserOut(
        id=user.id,
        display_name=user.display_name,
        status=user.status,
        active_family_id=user.active_family_id,
        identities=[
            IdentityOut(kind=i.kind, masked=i.masked, verified_at=i.verified_at) for i in identities
        ],
        created_at=user.created_at,
    )


@users_router.get("/me", response_model=UserOut, responses=_AUTH_ERRORS, summary="My profile")
async def get_me(auth: CurrentAuth, session: DbSession) -> UserOut:
    return await _user_out(session, auth.user_id)


@users_router.patch("/me", response_model=UserOut, responses=_AUTH_ERRORS, summary="Update profile")
async def update_me(body: UserUpdate, auth: CurrentAuth, session: DbSession) -> UserOut:
    user = await session.get_one(User, auth.user_id)
    user.display_name = body.display_name
    await session.flush()
    await audit.record(
        session,
        AuditAction.PROFILE_UPDATED,
        actor_user_id=auth.user_id,
        target_type="user",
        target_id=auth.user_id,
        details={"fields": ["display_name"]},
    )
    return await _user_out(session, auth.user_id)


@users_router.put(
    "/me/active-family",
    response_model=UserOut,
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse}},
    summary="Switch the active family",
)
async def set_active_family(
    body: ActiveFamilyUpdate, auth: CurrentAuth, session: DbSession
) -> UserOut:
    """The family ID is checked against the caller's memberships; never trusted as sent."""
    if body.family_id is not None:
        role = await session.scalar(select(func.mealth_family_role(body.family_id)))
        if role is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, "family_not_found", "Family not found.")
    user = await session.get_one(User, auth.user_id)
    user.active_family_id = body.family_id
    await session.flush()
    return await _user_out(session, auth.user_id)


@users_router.post(
    "/me/recovery-codes",
    response_model=RecoveryCodesResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**_AUTH_ERRORS, 403: {"model": ErrorResponse}},
    summary="Generate a new set of recovery codes (shown once)",
)
async def generate_recovery_codes(
    auth: CurrentAuth, session: DbSession, resources: Resources
) -> RecoveryCodesResponse:
    """Requires a recent sign-in. Replaces every earlier code."""
    now = datetime.now(UTC)
    window = timedelta(seconds=resources.settings.recent_auth_window_seconds)
    if now - auth.auth_time > window:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "reauthentication_required",
            "Sign in again to create recovery codes.",
        )
    pepper = resources.settings.auth_pepper.get_secret_value()
    await session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == auth.user_id))
    codes = list({generate_recovery_code() for _ in range(RECOVERY_CODE_COUNT * 2)})[
        :RECOVERY_CODE_COUNT
    ]
    session.add_all(
        RecoveryCode(
            user_id=auth.user_id,
            code_hash=recovery_code_hash(pepper, auth.user_id, code),
            created_at=now,
        )
        for code in codes
    )
    await audit.record(
        session,
        AuditAction.RECOVERY_CODES_GENERATED,
        actor_user_id=auth.user_id,
        target_type="user",
        target_id=auth.user_id,
        details={"count": len(codes)},
    )
    return RecoveryCodesResponse(codes=codes, generated_at=now)


# --- devices -------------------------------------------------------------------------


@devices_router.get(
    "", response_model=list[DeviceOut], responses=_AUTH_ERRORS, summary="My signed-in devices"
)
async def list_devices(auth: CurrentAuth, session: DbSession) -> list[DeviceOut]:
    rows = (
        await session.execute(
            select(AuthSession)
            .where(AuthSession.user_id == auth.user_id, AuthSession.revoked_at.is_(None))
            .order_by(AuthSession.last_active_at.desc())
        )
    ).scalars()
    return [
        DeviceOut(
            id=s.id,
            device_name=s.device_name,
            platform=s.platform,
            app_version=s.app_version,
            authenticated_at=s.authenticated_at,
            last_active_at=s.last_active_at,
            created_at=s.created_at,
            current=s.id == auth.session_id,
        )
        for s in rows
    ]


@devices_router.delete(
    "/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse}},
    summary="Sign out one device",
)
async def revoke_device(device_id: uuid.UUID, auth: CurrentAuth, session: DbSession) -> Response:
    owned = await session.scalar(
        select(AuthSession.id).where(
            AuthSession.id == device_id,
            AuthSession.user_id == auth.user_id,
            AuthSession.revoked_at.is_(None),
        )
    )
    if owned is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "device_not_found", "Device not found.")
    reason = RevokeReason.LOGOUT if device_id == auth.session_id else RevokeReason.USER_REVOKED
    await revoke_sessions(session, [device_id], reason)
    await audit.record(
        session,
        AuditAction.SESSION_REVOKED,
        actor_user_id=auth.user_id,
        ip_hash=auth.ip_hash,
        target_type="session",
        target_id=device_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@devices_router.post(
    "/revoke-others",
    response_model=RevokedCount,
    responses=_AUTH_ERRORS,
    summary="Sign out every other device",
)
async def revoke_other_devices(auth: CurrentAuth, session: DbSession) -> RevokedCount:
    others = (
        await session.execute(
            select(AuthSession.id).where(
                AuthSession.user_id == auth.user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.id != auth.session_id,
            )
        )
    ).scalars()
    revoked = await revoke_sessions(session, list(others), RevokeReason.USER_REVOKED)
    await audit.record(
        session,
        AuditAction.SESSION_REVOKED,
        actor_user_id=auth.user_id,
        ip_hash=auth.ip_hash,
        target_type="user",
        target_id=auth.user_id,
        details={"scope": "others", "count": revoked},
    )
    return RevokedCount(revoked=revoked)
