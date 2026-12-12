"""Family invitations.

* /families/{family_id}/invitations: managers create, list and revoke invitations.
* /invitations: the signed-in user's own pending invitations, and accept / decline.

An invitation is addressed to a phone number or email address, stored only as a keyed
hash. It becomes visible to whoever signs in with that identifier (verified by OTP), so
the person does not need an account when invited.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql.elements import ColumnElement

from app.api.auth import CurrentAuth
from app.api.deps import DbSession, Resources
from app.api.family_access import CurrentFamily
from app.api.v1.families import validate_member_ids
from app.core.errors import ApiError, ErrorDetail, ErrorResponse
from app.modules.audit import service as audit
from app.modules.audit.service import AuditAction
from app.modules.auth.identifiers import InvalidIdentifierError, parse_identifier
from app.modules.auth.models import User, UserIdentity
from app.modules.families.models import (
    CaregiverAssignment,
    Family,
    FamilyInvitation,
    FamilyMembership,
)
from app.modules.families.permissions import FamilyRole, Permission, can_manage
from app.modules.families.schemas import InvitationCreate, InvitationOut

family_invitations_router = APIRouter(prefix="/families", tags=["invitations"])
my_invitations_router = APIRouter(prefix="/invitations", tags=["invitations"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
}


def _out(invitation: FamilyInvitation) -> InvitationOut:
    return InvitationOut.model_validate(invitation, from_attributes=True)


def _now() -> datetime:
    return datetime.now(UTC)


@family_invitations_router.post(
    "/{family_id}/invitations",
    response_model=InvitationOut,
    status_code=status.HTTP_201_CREATED,
    responses={**_ERRORS, 422: {"model": ErrorResponse}},
    summary="Invite someone by phone number or email",
)
async def create_invitation(
    body: InvitationCreate, access: CurrentFamily, session: DbSession, resources: Resources
) -> InvitationOut:
    await access.require(Permission.INVITATIONS_MANAGE)
    role = FamilyRole(body.role)
    if not can_manage(access.role, role):
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "permission_denied",
            "Your role cannot invite with that role.",
        )
    if body.member_ids and role is not FamilyRole.CAREGIVER:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "assignments_require_caregiver",
            "Only caregivers are assigned to specific profiles.",
        )
    member_ids = await validate_member_ids(session, access.family_id, body.member_ids)
    try:
        identifier = parse_identifier(
            body.identifier, default_region=resources.settings.default_phone_region
        )
    except InvalidIdentifierError as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_identifier",
            str(exc),
            [ErrorDetail(field="identifier", message=str(exc))],
        ) from None
    lookup = identifier.lookup_hash(resources.settings.auth_pepper.get_secret_value())
    now = _now()

    existing_user = await session.scalar(
        select(UserIdentity.user_id).where(UserIdentity.lookup_hash == lookup)
    )
    if existing_user is not None:
        already = await session.scalar(
            select(FamilyMembership.id).where(
                FamilyMembership.family_id == access.family_id,
                FamilyMembership.user_id == existing_user,
                FamilyMembership.status == "active",
            )
        )
        if already is not None:
            raise ApiError(
                status.HTTP_409_CONFLICT, "already_member", "That person is already in this family."
            )

    # Expired invitations no longer block a fresh one to the same person.
    await session.execute(
        update(FamilyInvitation)
        .where(
            FamilyInvitation.family_id == access.family_id,
            FamilyInvitation.lookup_hash == lookup,
            FamilyInvitation.status == "pending",
            FamilyInvitation.expires_at <= now,
        )
        .values(status="revoked", responded_at=now)
    )
    family_name = await session.scalar(select(Family.name).where(Family.id == access.family_id))
    inviter_name = await session.scalar(select(User.display_name).where(User.id == access.user_id))
    invitation = FamilyInvitation(
        family_id=access.family_id,
        family_name=family_name or "",
        inviter_name=inviter_name or "A family member",
        invited_by_user_id=access.user_id,
        role=role.value,
        identifier_kind=identifier.kind.value,
        lookup_hash=lookup,
        identifier_masked=identifier.masked,
        member_ids=member_ids,
        status="pending",
        expires_at=now + timedelta(days=resources.settings.invitation_ttl_days),
    )
    session.add(invitation)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "invitation_exists",
            "That person already has a pending invitation.",
        ) from None
    await audit.record(
        session,
        AuditAction.INVITATION_CREATED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="invitation",
        target_id=invitation.id,
        details={
            "role": role.value,
            "channel": identifier.kind.value,
            "assigned_count": len(member_ids),
        },
    )
    return _out(invitation)


@family_invitations_router.get(
    "/{family_id}/invitations",
    response_model=list[InvitationOut],
    responses=_ERRORS,
    summary="Invitations sent for this family",
)
async def list_family_invitations(access: CurrentFamily, session: DbSession) -> list[InvitationOut]:
    await access.require(Permission.INVITATIONS_MANAGE)
    rows = (
        await session.execute(
            select(FamilyInvitation)
            .where(FamilyInvitation.family_id == access.family_id)
            .order_by(FamilyInvitation.created_at.desc())
            .limit(200)
        )
    ).scalars()
    return [_out(i) for i in rows]


@family_invitations_router.delete(
    "/{family_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
    summary="Cancel a pending invitation",
)
async def revoke_invitation(
    invitation_id: uuid.UUID, access: CurrentFamily, session: DbSession
) -> Response:
    await access.require(Permission.INVITATIONS_MANAGE)
    revoked = (
        await session.execute(
            update(FamilyInvitation)
            .where(
                FamilyInvitation.id == invitation_id,
                FamilyInvitation.family_id == access.family_id,
                FamilyInvitation.status == "pending",
            )
            .values(status="revoked", responded_at=_now())
            .returning(FamilyInvitation.id)
        )
    ).scalar_one_or_none()
    if revoked is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "invitation_not_found", "No pending invitation found."
        )
    await audit.record(
        session,
        AuditAction.INVITATION_REVOKED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="invitation",
        target_id=invitation_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- the invitee's side --------------------------------------------------------------


def _addressed_to_me() -> ColumnElement[bool]:
    return FamilyInvitation.lookup_hash == func.any_(func.mealth_user_identifier_hashes())


@my_invitations_router.get(
    "", response_model=list[InvitationOut], responses=_ERRORS, summary="Invitations for me"
)
async def list_my_invitations(auth: CurrentAuth, session: DbSession) -> list[InvitationOut]:
    rows = (
        await session.execute(
            select(FamilyInvitation)
            .where(
                _addressed_to_me(),
                FamilyInvitation.status == "pending",
                FamilyInvitation.expires_at > _now(),
            )
            .order_by(FamilyInvitation.created_at.desc())
        )
    ).scalars()
    return [_out(i) for i in rows]


async def _my_pending_invitation(session: DbSession, invitation_id: uuid.UUID) -> FamilyInvitation:
    invitation = await session.scalar(
        select(FamilyInvitation)
        .where(FamilyInvitation.id == invitation_id, _addressed_to_me())
        .with_for_update()
    )
    if invitation is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "invitation_not_found", "Invitation not found.")
    if invitation.status != "pending":
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "invitation_not_pending",
            f"This invitation was already {invitation.status}.",
        )
    if invitation.expires_at <= _now():
        raise ApiError(status.HTTP_410_GONE, "invitation_expired", "This invitation has expired.")
    return invitation


@my_invitations_router.post(
    "/{invitation_id}/accept",
    response_model=InvitationOut,
    responses={**_ERRORS, 410: {"model": ErrorResponse}},
    summary="Join the family",
)
async def accept_invitation(
    invitation_id: uuid.UUID, auth: CurrentAuth, session: DbSession
) -> InvitationOut:
    invitation = await _my_pending_invitation(session, invitation_id)
    family_live = await session.scalar(
        select(func.count()).where(
            FamilyMembership.family_id == invitation.family_id,
            FamilyMembership.status == "active",
            FamilyMembership.user_id == auth.user_id,
        )
    )
    if family_live:
        raise ApiError(
            status.HTTP_409_CONFLICT, "already_member", "You are already in this family."
        )
    membership = FamilyMembership(
        family_id=invitation.family_id,
        user_id=auth.user_id,
        role=invitation.role,
        status="active",
        created_by_user_id=invitation.invited_by_user_id,
    )
    session.add(membership)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "already_member", "You are already in this family."
        ) from None
    if invitation.role == FamilyRole.CAREGIVER.value and invitation.member_ids:
        session.add_all(
            CaregiverAssignment(
                family_id=invitation.family_id, membership_id=membership.id, member_id=m
            )
            for m in invitation.member_ids
        )
        await session.flush()
    now = _now()
    await session.execute(
        update(FamilyInvitation)
        .where(FamilyInvitation.id == invitation.id)
        .values(status="accepted", responded_at=now, accepted_by_user_id=auth.user_id)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(User)
        .where(User.id == auth.user_id, User.active_family_id.is_(None))
        .values(active_family_id=invitation.family_id)
    )
    await audit.record(
        session,
        AuditAction.INVITATION_ACCEPTED,
        actor_user_id=auth.user_id,
        family_id=invitation.family_id,
        target_type="membership",
        target_id=membership.id,
        details={"invitation_id": str(invitation.id), "role": invitation.role},
    )
    await session.refresh(invitation)
    return _out(invitation)


@my_invitations_router.post(
    "/{invitation_id}/decline",
    response_model=InvitationOut,
    responses={**_ERRORS, 410: {"model": ErrorResponse}},
    summary="Decline an invitation",
)
async def decline_invitation(
    invitation_id: uuid.UUID, auth: CurrentAuth, session: DbSession
) -> InvitationOut:
    invitation = await _my_pending_invitation(session, invitation_id)
    invitation.status = "declined"
    invitation.responded_at = _now()
    await session.flush()
    await audit.record(
        session,
        AuditAction.INVITATION_DECLINED,
        actor_user_id=auth.user_id,
        family_id=invitation.family_id,
        target_type="invitation",
        target_id=invitation.id,
    )
    return _out(invitation)
