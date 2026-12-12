"""/api/v1/families: families, member profiles, access (memberships) and audit history."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.sql.selectable import ScalarSelect

from app.api.auth import CurrentAuth
from app.api.deps import DbSession
from app.api.family_access import CurrentFamily, FamilyAccess
from app.core.errors import ApiError, ErrorResponse
from app.modules.audit import service as audit
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditAction
from app.modules.auth.models import User
from app.modules.families.models import (
    CaregiverAssignment,
    Family,
    FamilyMember,
    FamilyMembership,
)
from app.modules.families.permissions import (
    ROLE_PERMISSIONS,
    FamilyRole,
    Permission,
    can_manage,
)
from app.modules.families.schemas import (
    AuditEventOut,
    FamilyCreate,
    FamilyDetail,
    FamilySummary,
    FamilyUpdate,
    MemberCreate,
    MemberOut,
    MembershipOut,
    MembershipUpdate,
    MemberUpdate,
    TransferOwnership,
)

router = APIRouter(prefix="/families", tags=["families"])

MAX_FAMILIES_PER_USER = 20

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
}


def _now() -> datetime:
    return datetime.now(UTC)


def _member_count() -> ScalarSelect[int]:
    return (
        select(func.count())
        .where(FamilyMembership.family_id == Family.id, FamilyMembership.status == "active")
        .correlate(Family)
        .scalar_subquery()
    )


async def _family_detail(
    session: DbSession, family_id: uuid.UUID, user_id: uuid.UUID, role: FamilyRole
) -> FamilyDetail:
    session.expire_all()
    row = (
        await session.execute(
            select(Family, _member_count().label("member_count")).where(Family.id == family_id)
        )
    ).one()
    family, count = row
    active = await session.scalar(select(User.active_family_id).where(User.id == user_id))
    return FamilyDetail(
        id=family.id,
        name=family.name,
        role=role,
        member_count=int(count),
        created_at=family.created_at,
        permissions=sorted(ROLE_PERMISSIONS[role]),
        is_active=active == family.id,
    )


# --- families ------------------------------------------------------------------------


@router.get("", response_model=list[FamilySummary], responses=_ERRORS, summary="My families")
async def list_families(auth: CurrentAuth, session: DbSession) -> list[FamilySummary]:
    rows = (
        await session.execute(
            select(Family, FamilyMembership.role, _member_count().label("member_count"))
            .join(FamilyMembership, FamilyMembership.family_id == Family.id)
            .where(
                FamilyMembership.user_id == auth.user_id,
                FamilyMembership.status == "active",
                Family.deleted_at.is_(None),
            )
            .order_by(Family.created_at)
        )
    ).all()
    return [
        FamilySummary(
            id=family.id,
            name=family.name,
            role=FamilyRole(role),
            member_count=int(count),
            created_at=family.created_at,
        )
        for family, role, count in rows
    ]


@router.post(
    "",
    response_model=FamilyDetail,
    status_code=status.HTTP_201_CREATED,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Create a family (you become its owner)",
)
async def create_family(body: FamilyCreate, auth: CurrentAuth, session: DbSession) -> FamilyDetail:
    owned = await session.scalar(
        select(func.count()).where(
            FamilyMembership.user_id == auth.user_id,
            FamilyMembership.status == "active",
            FamilyMembership.role == FamilyRole.OWNER.value,
        )
    )
    if int(owned or 0) >= MAX_FAMILIES_PER_USER:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "family_limit_reached",
            "You own the maximum number of families.",
        )
    family = Family(name=body.name, created_by_user_id=auth.user_id)
    session.add(family)
    await session.flush()
    membership = FamilyMembership(
        family_id=family.id,
        user_id=auth.user_id,
        role=FamilyRole.OWNER.value,
        status="active",
        created_by_user_id=auth.user_id,
    )
    session.add(membership)
    await session.flush()
    await session.execute(
        update(User)
        .where(User.id == auth.user_id, User.active_family_id.is_(None))
        .values(active_family_id=family.id)
    )
    await audit.record(
        session,
        AuditAction.FAMILY_CREATED,
        actor_user_id=auth.user_id,
        family_id=family.id,
        target_type="family",
        target_id=family.id,
    )
    return await _family_detail(session, family.id, auth.user_id, FamilyRole.OWNER)


@router.get("/{family_id}", response_model=FamilyDetail, responses=_ERRORS, summary="A family")
async def get_family(access: CurrentFamily, session: DbSession) -> FamilyDetail:
    await access.require(Permission.FAMILY_READ)
    return await _family_detail(session, access.family_id, access.user_id, access.role)


@router.patch("/{family_id}", response_model=FamilyDetail, responses=_ERRORS, summary="Rename")
async def update_family(
    body: FamilyUpdate, access: CurrentFamily, session: DbSession
) -> FamilyDetail:
    await access.require(Permission.FAMILY_UPDATE)
    await session.execute(
        update(Family).where(Family.id == access.family_id).values(name=body.name)
    )
    await audit.record(
        session,
        AuditAction.FAMILY_UPDATED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="family",
        target_id=access.family_id,
        details={"fields": ["name"]},
    )
    return await _family_detail(session, access.family_id, access.user_id, access.role)


@router.post(
    "/{family_id}/transfer-ownership",
    response_model=FamilyDetail,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Make another member the owner (you become an administrator)",
)
async def transfer_ownership(
    body: TransferOwnership, access: CurrentFamily, session: DbSession
) -> FamilyDetail:
    await access.require(Permission.FAMILY_TRANSFER_OWNERSHIP)
    if body.new_owner_user_id == access.user_id:
        raise ApiError(status.HTTP_409_CONFLICT, "already_owner", "You already own this family.")
    target = await session.scalar(
        select(FamilyMembership.id).where(
            FamilyMembership.family_id == access.family_id,
            FamilyMembership.user_id == body.new_owner_user_id,
            FamilyMembership.status == "active",
        )
    )
    if target is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "membership_not_found", "That person is not in this family."
        )
    try:
        await session.execute(
            text("SELECT mealth_transfer_family_ownership(:family_id, :target)"),
            {"family_id": access.family_id, "target": body.new_owner_user_id},
        )
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "22023":
            raise ApiError(
                status.HTTP_409_CONFLICT, "transfer_not_allowed", "Ownership cannot be transferred."
            ) from None
        raise
    await audit.record(
        session,
        AuditAction.OWNERSHIP_TRANSFERRED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="membership",
        target_id=target,
        details={"from_role": "owner", "new_role": "admin"},
    )
    return await _family_detail(session, access.family_id, access.user_id, FamilyRole.ADMIN)


@router.post(
    "/{family_id}/leave",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Leave a family",
)
async def leave_family(access: CurrentFamily, session: DbSession) -> Response:
    if access.role is FamilyRole.OWNER:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "owner_must_transfer",
            "Transfer ownership to someone else before leaving.",
        )
    await session.execute(
        update(FamilyMembership)
        .where(FamilyMembership.id == access.membership_id)
        .values(status="left", ended_at=_now(), updated_by_user_id=access.user_id)
    )
    await session.execute(
        update(User)
        .where(User.id == access.user_id, User.active_family_id == access.family_id)
        .values(active_family_id=None)
    )
    await audit.record(
        session,
        AuditAction.FAMILY_LEFT,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="membership",
        target_id=access.membership_id,
        details={"role": access.role.value},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- member profiles -----------------------------------------------------------------


def _member_out(member: FamilyMember) -> MemberOut:
    return MemberOut.model_validate(member, from_attributes=True)


async def _visible_member(
    session: DbSession, access: FamilyAccess, member_id: uuid.UUID
) -> FamilyMember:
    # Row-level security hides profiles a caregiver is not assigned to; the family_id
    # filter makes a profile from another family indistinguishable from a missing one.
    member = await session.scalar(
        select(FamilyMember).where(
            FamilyMember.id == member_id,
            FamilyMember.family_id == access.family_id,
            FamilyMember.deleted_at.is_(None),
        )
    )
    if member is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "member_not_found", "Member not found.")
    return member


async def _require_family_user(
    session: DbSession, family_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    exists = await session.scalar(
        select(FamilyMembership.id).where(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == user_id,
            FamilyMembership.status == "active",
        )
    )
    if exists is None:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_linked_user",
            "A profile can only be linked to someone in this family.",
        )


def _duplicate_link() -> ApiError:
    return ApiError(
        status.HTTP_409_CONFLICT,
        "profile_already_linked",
        "That person already has a profile in this family.",
    )


@router.get(
    "/{family_id}/members",
    response_model=list[MemberOut],
    responses=_ERRORS,
    summary="Member profiles you can see",
)
async def list_members(access: CurrentFamily, session: DbSession) -> list[MemberOut]:
    await access.require(Permission.MEMBERS_READ)
    rows = (
        await session.execute(
            select(FamilyMember)
            .where(FamilyMember.family_id == access.family_id, FamilyMember.deleted_at.is_(None))
            .order_by(FamilyMember.created_at)
        )
    ).scalars()
    return [_member_out(m) for m in rows]


@router.post(
    "/{family_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Add a member profile",
)
async def create_member(body: MemberCreate, access: CurrentFamily, session: DbSession) -> MemberOut:
    await access.require(Permission.MEMBERS_MANAGE)
    if body.linked_user_id is not None:
        await _require_family_user(session, access.family_id, body.linked_user_id)
    member = FamilyMember(
        family_id=access.family_id,
        display_name=body.display_name,
        relationship=body.relationship,
        date_of_birth=body.date_of_birth,
        linked_user_id=body.linked_user_id,
        created_by_user_id=access.user_id,
        updated_by_user_id=access.user_id,
    )
    session.add(member)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError:
        raise _duplicate_link() from None
    await audit.record(
        session,
        AuditAction.MEMBER_CREATED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="member",
        target_id=member.id,
    )
    return _member_out(member)


@router.get(
    "/{family_id}/members/{member_id}",
    response_model=MemberOut,
    responses=_ERRORS,
    summary="A member profile (access is audited)",
)
async def get_member(member_id: uuid.UUID, access: CurrentFamily, session: DbSession) -> MemberOut:
    await access.require(Permission.MEMBERS_READ)
    member = await _visible_member(session, access, member_id)
    await audit.record(
        session,
        AuditAction.MEMBER_VIEWED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="member",
        target_id=member.id,
    )
    return _member_out(member)


@router.patch(
    "/{family_id}/members/{member_id}",
    response_model=MemberOut,
    responses={**_ERRORS, 409: {"model": ErrorResponse, "description": "Version conflict"}},
    summary="Edit a member profile",
)
async def update_member(
    member_id: uuid.UUID, body: MemberUpdate, access: CurrentFamily, session: DbSession
) -> MemberOut:
    await access.require(Permission.MEMBERS_MANAGE)
    changes: dict[str, Any] = {
        name: getattr(body, name) for name in body.model_fields_set if name != "version"
    }
    if "display_name" in changes and changes["display_name"] is None:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", "A name is required."
        )
    if changes.get("linked_user_id") is not None:
        await _require_family_user(session, access.family_id, changes["linked_user_id"])
    try:
        async with session.begin_nested():
            updated = (
                await session.execute(
                    update(FamilyMember)
                    .where(
                        FamilyMember.id == member_id,
                        FamilyMember.family_id == access.family_id,
                        FamilyMember.deleted_at.is_(None),
                        FamilyMember.version == body.version,
                    )
                    .values(
                        **changes,
                        version=FamilyMember.version + 1,
                        updated_by_user_id=access.user_id,
                    )
                    .returning(FamilyMember)
                    .execution_options(synchronize_session=False)
                )
            ).scalar_one_or_none()
    except IntegrityError:
        raise _duplicate_link() from None
    if updated is None:
        current = await _visible_member(session, access, member_id)  # 404 if not visible
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "version_conflict",
            f"This profile was changed by someone else (now version {current.version}).",
        )
    await audit.record(
        session,
        AuditAction.MEMBER_UPDATED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="member",
        target_id=member_id,
        details={"fields": sorted(changes), "version": updated.version},
    )
    return _member_out(updated)


@router.delete(
    "/{family_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
    summary="Remove a member profile",
)
async def delete_member(
    member_id: uuid.UUID, access: CurrentFamily, session: DbSession
) -> Response:
    await access.require(Permission.MEMBERS_MANAGE)
    member = await _visible_member(session, access, member_id)
    await session.execute(
        update(FamilyMember)
        .where(FamilyMember.id == member.id)
        .values(deleted_at=_now(), updated_by_user_id=access.user_id)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(CaregiverAssignment).where(CaregiverAssignment.member_id == member.id)
    )
    await audit.record(
        session,
        AuditAction.MEMBER_DELETED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="member",
        target_id=member.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- access (memberships) ------------------------------------------------------------


async def _membership_out(
    session: DbSession, access: FamilyAccess, membership_ids: list[uuid.UUID] | None = None
) -> list[MembershipOut]:
    query = (
        select(FamilyMembership, User.display_name)
        .join(User, User.id == FamilyMembership.user_id)
        .where(FamilyMembership.family_id == access.family_id, FamilyMembership.status == "active")
        .order_by(FamilyMembership.created_at)
    )
    if membership_ids is not None:
        query = query.where(FamilyMembership.id.in_(membership_ids))
    rows = (await session.execute(query)).all()
    assignments: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for membership_id, member_id in (
        await session.execute(
            select(CaregiverAssignment.membership_id, CaregiverAssignment.member_id).where(
                CaregiverAssignment.family_id == access.family_id
            )
        )
    ).all():
        assignments[membership_id].append(member_id)
    return [
        MembershipOut(
            id=m.id,
            user_id=m.user_id,
            display_name=name,
            role=FamilyRole(m.role),
            assigned_member_ids=sorted(assignments.get(m.id, [])),
            joined_at=m.created_at,
            is_you=m.user_id == access.user_id,
        )
        for m, name in rows
    ]


@dataclass(frozen=True, slots=True)
class _Target:
    id: uuid.UUID
    user_id: uuid.UUID
    role: FamilyRole


async def _managed_membership(
    session: DbSession, access: FamilyAccess, membership_id: uuid.UUID
) -> _Target:
    await access.require(Permission.ACCESS_MANAGE)
    row = (
        await session.execute(
            select(FamilyMembership.id, FamilyMembership.user_id, FamilyMembership.role).where(
                FamilyMembership.id == membership_id,
                FamilyMembership.family_id == access.family_id,
                FamilyMembership.status == "active",
            )
        )
    ).one_or_none()
    if row is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "membership_not_found", "Membership not found.")
    target = _Target(row.id, row.user_id, FamilyRole(row.role))
    if target.user_id == access.user_id:
        raise ApiError(
            status.HTTP_403_FORBIDDEN, "cannot_manage_self", "You cannot change your own access."
        )
    if not can_manage(access.role, target.role):
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "permission_denied",
            "Your role cannot change this person's access.",
        )
    # Lock the row (FOR UPDATE also re-checks the UPDATE policy) and make sure it did
    # not change role or status since it was read.
    locked = await session.scalar(
        select(FamilyMembership.role)
        .where(FamilyMembership.id == target.id, FamilyMembership.status == "active")
        .with_for_update()
    )
    if locked != target.role.value:
        raise ApiError(
            status.HTTP_409_CONFLICT, "membership_changed", "This person's access just changed."
        )
    return target


async def validate_member_ids(
    session: DbSession, family_id: uuid.UUID, member_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    unique = sorted(set(member_ids))
    if not unique:
        return []
    found = set(
        (
            await session.execute(
                select(FamilyMember.id).where(
                    FamilyMember.id.in_(unique),
                    FamilyMember.family_id == family_id,
                    FamilyMember.deleted_at.is_(None),
                )
            )
        ).scalars()
    )
    if found != set(unique):
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_member_ids",
            "Some profiles do not belong to this family.",
        )
    return unique


@router.get(
    "/{family_id}/memberships",
    response_model=list[MembershipOut],
    responses=_ERRORS,
    summary="People with access to this family",
)
async def list_memberships(access: CurrentFamily, session: DbSession) -> list[MembershipOut]:
    await access.require(Permission.FAMILY_READ)
    return await _membership_out(session, access)


@router.patch(
    "/{family_id}/memberships/{membership_id}",
    response_model=MembershipOut,
    responses={**_ERRORS, 422: {"model": ErrorResponse}},
    summary="Change a person's role or caregiver assignments",
)
async def update_membership(
    membership_id: uuid.UUID, body: MembershipUpdate, access: CurrentFamily, session: DbSession
) -> MembershipOut:
    target = await _managed_membership(session, access, membership_id)
    old_role = target.role
    new_role = FamilyRole(body.role) if body.role is not None else old_role
    if not can_manage(access.role, new_role):
        raise ApiError(
            status.HTTP_403_FORBIDDEN, "permission_denied", "Your role cannot grant that role."
        )
    if body.assigned_member_ids is not None and new_role is not FamilyRole.CAREGIVER:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "assignments_require_caregiver",
            "Only caregivers are assigned to specific profiles.",
        )
    if new_role is not old_role:
        await session.execute(
            update(FamilyMembership)
            .where(FamilyMembership.id == target.id)
            .values(role=new_role.value, updated_by_user_id=access.user_id)
            .execution_options(synchronize_session=False)
        )
        await audit.record(
            session,
            AuditAction.ROLE_CHANGED,
            actor_user_id=access.user_id,
            family_id=access.family_id,
            target_type="membership",
            target_id=target.id,
            details={"from": old_role.value, "to": new_role.value},
        )
    if new_role is not FamilyRole.CAREGIVER or body.assigned_member_ids is not None:
        await session.execute(
            delete(CaregiverAssignment).where(CaregiverAssignment.membership_id == target.id)
        )
    if body.assigned_member_ids is not None:
        member_ids = await validate_member_ids(session, access.family_id, body.assigned_member_ids)
        session.add_all(
            CaregiverAssignment(family_id=access.family_id, membership_id=target.id, member_id=m)
            for m in member_ids
        )
        await session.flush()
        await audit.record(
            session,
            AuditAction.ASSIGNMENTS_CHANGED,
            actor_user_id=access.user_id,
            family_id=access.family_id,
            target_type="membership",
            target_id=target.id,
            details={"assigned_count": len(member_ids)},
        )
    session.expire_all()
    [result] = await _membership_out(session, access, [target.id])
    return result


@router.delete(
    "/{family_id}/memberships/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
    summary="Remove a person's access to this family",
)
async def revoke_membership(
    membership_id: uuid.UUID, access: CurrentFamily, session: DbSession
) -> Response:
    target = await _managed_membership(session, access, membership_id)
    await session.execute(
        update(FamilyMembership)
        .where(FamilyMembership.id == target.id)
        .values(status="revoked", ended_at=_now(), updated_by_user_id=access.user_id)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(CaregiverAssignment).where(CaregiverAssignment.membership_id == target.id)
    )
    await session.execute(
        update(User)
        .where(User.id == target.user_id, User.active_family_id == access.family_id)
        .values(active_family_id=None)
    )
    await audit.record(
        session,
        AuditAction.ACCESS_REVOKED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="membership",
        target_id=target.id,
        details={"role": target.role.value},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- audit history -------------------------------------------------------------------


@router.get(
    "/{family_id}/audit-events",
    response_model=list[AuditEventOut],
    responses=_ERRORS,
    summary="Security and access history for this family",
)
async def list_audit_events(
    access: CurrentFamily,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before: Annotated[int | None, Query(ge=1, description="chain_position cursor")] = None,
) -> list[AuditEventOut]:
    await access.require(Permission.AUDIT_READ)
    query = (
        select(AuditEvent)
        .where(AuditEvent.family_id == access.family_id)
        .order_by(AuditEvent.chain_position.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(AuditEvent.chain_position < before)
    rows = (await session.execute(query)).scalars()
    return [AuditEventOut.model_validate(e, from_attributes=True) for e in rows]
