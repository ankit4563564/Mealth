"""Request and response bodies for /api/v1/families and /api/v1/invitations."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.families.permissions import FamilyRole, Permission

AssignableRole = Literal["admin", "caregiver", "member"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FamilyCreate(_Strict):
    name: str = Field(min_length=1, max_length=80)


class FamilyUpdate(_Strict):
    name: str = Field(min_length=1, max_length=80)


class FamilySummary(BaseModel):
    id: uuid.UUID
    name: str
    role: FamilyRole
    member_count: int
    created_at: datetime


class FamilyDetail(FamilySummary):
    permissions: list[Permission]
    is_active: bool


class TransferOwnership(_Strict):
    new_owner_user_id: uuid.UUID


class MemberCreate(_Strict):
    display_name: str = Field(min_length=1, max_length=80)
    relationship: str | None = Field(default=None, min_length=1, max_length=40)
    date_of_birth: date | None = None
    # Links the profile to a family user (e.g. "this is me"); must be an active member.
    linked_user_id: uuid.UUID | None = None


class MemberUpdate(_Strict):
    # Optimistic concurrency: the version the client last saw.
    version: int = Field(ge=1)
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    relationship: str | None = Field(default=None, min_length=1, max_length=40)
    date_of_birth: date | None = None
    linked_user_id: uuid.UUID | None = None


class MemberOut(BaseModel):
    id: uuid.UUID
    family_id: uuid.UUID
    display_name: str
    relationship: str | None
    date_of_birth: date | None
    linked_user_id: uuid.UUID | None
    version: int
    created_at: datetime
    updated_at: datetime


class MembershipOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    display_name: str | None
    role: FamilyRole
    assigned_member_ids: list[uuid.UUID]
    joined_at: datetime
    is_you: bool


class MembershipUpdate(_Strict):
    role: AssignableRole | None = None
    # Only meaningful for caregivers; replaces the current assignments.
    assigned_member_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)


class InvitationCreate(_Strict):
    identifier: str = Field(min_length=3, max_length=254)
    role: AssignableRole
    member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class InvitationOut(BaseModel):
    id: uuid.UUID
    family_id: uuid.UUID
    family_name: str
    inviter_name: str
    role: AssignableRole
    identifier_masked: str
    member_ids: list[uuid.UUID]
    status: Literal["pending", "accepted", "declined", "revoked"]
    expires_at: datetime
    created_at: datetime
    responded_at: datetime | None


class AuditEventOut(BaseModel):
    id: uuid.UUID
    chain_position: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: uuid.UUID | None
    outcome: str
    details: dict[str, object]
