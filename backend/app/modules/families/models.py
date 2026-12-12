"""Family-owned tables. All of them are protected by PostgreSQL row-level security
(policies in migration 0002); application checks are the first line of defence."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import ARRAY, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import AuditMixin, Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Family(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "families"

    name: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))

    __table_args__ = (CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="name_length"),)


class FamilyMembership(UUIDPrimaryKeyMixin, TimestampMixin, AuditMixin, Base):
    """A user's access to a family, with a role."""

    __tablename__ = "family_memberships"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    ended_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint("role IN ('owner', 'admin', 'caregiver', 'member')", name="role_valid"),
        CheckConstraint("status IN ('active', 'revoked', 'left')", name="status_valid"),
        # One active membership per user and family (no duplicates) …
        Index(
            "uq_family_memberships_family_id_user_id_active",
            "family_id",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        # … and exactly one active owner per family at any moment.
        Index(
            "uq_family_memberships_family_id_owner",
            "family_id",
            unique=True,
            postgresql_where=text("status = 'active' AND role = 'owner'"),
        ),
    )


class FamilyMember(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, AuditMixin, Base):
    """A person whose health Mealth organises (may or may not have an account)."""

    __tablename__ = "family_members"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    display_name: Mapped[str] = mapped_column(Text)
    relationship: Mapped[str | None] = mapped_column(Text)
    date_of_birth: Mapped[date | None]
    linked_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column(server_default="1")

    __table_args__ = (
        CheckConstraint("char_length(display_name) BETWEEN 1 AND 80", name="display_name_length"),
        CheckConstraint(
            "relationship IS NULL OR char_length(relationship) BETWEEN 1 AND 40",
            name="relationship_length",
        ),
        Index(
            "ix_family_members_family_id_live",
            "family_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_family_members_family_id_linked_user_id",
            "family_id",
            "linked_user_id",
            unique=True,
            postgresql_where=text("linked_user_id IS NOT NULL AND deleted_at IS NULL"),
        ),
    )


class CaregiverAssignment(UUIDPrimaryKeyMixin, Base):
    """Which family members a caregiver membership may access."""

    __tablename__ = "caregiver_assignments"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    membership_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("family_memberships.id", ondelete="CASCADE")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("family_members.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (UniqueConstraint("membership_id", "member_id"),)


class FamilyInvitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "family_invitations"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    # Snapshots so the invitee (not yet a member, so unable to read the family) sees context.
    family_name: Mapped[str] = mapped_column(Text)
    inviter_name: Mapped[str] = mapped_column(Text)
    invited_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(Text)
    identifier_kind: Mapped[str] = mapped_column(Text)
    lookup_hash: Mapped[str] = mapped_column(Text, index=True)
    identifier_masked: Mapped[str] = mapped_column(Text)
    member_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=text("'{}'::uuid[]")
    )
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    expires_at: Mapped[datetime]
    responded_at: Mapped[datetime | None]
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    __table_args__ = (
        CheckConstraint("role IN ('admin', 'caregiver', 'member')", name="role_valid"),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'revoked')", name="status_valid"
        ),
        CheckConstraint("identifier_kind IN ('phone', 'email')", name="identifier_kind_valid"),
        Index(
            "uq_family_invitations_family_id_lookup_hash_pending",
            "family_id",
            "lookup_hash",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
