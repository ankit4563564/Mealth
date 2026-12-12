"""Identity and authentication tables.

These tables are not family-owned, so they are protected by application logic rather than
row-level security: every query is keyed by a value only the legitimate caller can
present (a token hash, a challenge ID plus code, or the authenticated user ID).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class UserStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    display_name: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=UserStatus.ACTIVE.value)
    active_family_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("families.id", ondelete="SET NULL", use_alter=True)
    )

    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended', 'deleted')", name="status_valid"),
        CheckConstraint(
            "display_name IS NULL OR char_length(display_name) BETWEEN 1 AND 80",
            name="display_name_length",
        ),
    )


class UserIdentity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A verified phone number or email address, stored only as a keyed hash + mask."""

    __tablename__ = "user_identities"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(Text)
    lookup_hash: Mapped[str] = mapped_column(Text, unique=True)
    masked: Mapped[str] = mapped_column(Text)
    verified_at: Mapped[datetime]

    __table_args__ = (CheckConstraint("kind IN ('phone', 'email')", name="kind_valid"),)


class OtpChallenge(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "otp_challenges"

    lookup_hash: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    masked: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text, server_default="sign_in")
    code_hash: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(server_default="0")
    max_attempts: Mapped[int]
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    consumed_at: Mapped[datetime | None]
    invalidated_at: Mapped[datetime | None]
    ip_hash: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("kind IN ('phone', 'email')", name="kind_valid"),
        CheckConstraint("attempts >= 0 AND attempts <= max_attempts", name="attempts_valid"),
        Index("ix_otp_challenges_lookup_hash_created_at", "lookup_hash", "created_at"),
    )


class AuthRateEvent(UUIDPrimaryKeyMixin, Base):
    """Sliding-window counters for rate limits (OTP requests, failed verifications, …)."""

    __tablename__ = "auth_rate_events"

    action: Mapped[str] = mapped_column(Text)
    key_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (
        Index("ix_auth_rate_events_action_key_hash_created_at", "action", "key_hash", "created_at"),
    )


class AuthSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A signed-in device. Revoking it invalidates its refresh tokens and access tokens."""

    __tablename__ = "auth_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    device_name: Mapped[str] = mapped_column(Text)
    platform: Mapped[str] = mapped_column(Text)
    app_version: Mapped[str | None] = mapped_column(Text)
    authenticated_at: Mapped[datetime]
    last_active_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    revoke_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index(
            "ix_auth_sessions_user_id_active",
            "user_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
        CheckConstraint("char_length(device_name) BETWEEN 1 AND 100", name="device_name_length"),
    )


class RefreshToken(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "refresh_tokens"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class RecoveryCode(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "recovery_codes"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(Text)
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (UniqueConstraint("user_id", "code_hash"),)
