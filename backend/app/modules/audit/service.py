"""Write-only audit trail.

Rules for callers (see docs/security/AUDIT_LOGGING.md):

* ``details`` holds identifiers, roles and counts only: never tokens, codes, contact
  details, names, or medical content.
* The database assigns ``chain_position``, ``prev_hash`` and ``hash`` in a trigger and
  rejects UPDATE, DELETE and TRUNCATE, so the API cannot rewrite history.
* Failures that roll back the request (e.g. a wrong OTP) are recorded with
  :func:`record_detached`, which commits in its own transaction.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import request_id_var
from app.modules.audit.models import AuditEvent

logger = logging.getLogger(__name__)


class AuditAction:
    LOGIN = "auth.login"
    LOGIN_FAILED = "auth.login_failed"
    OTP_REQUESTED = "auth.otp_requested"
    OTP_RATE_LIMITED = "auth.otp_rate_limited"
    LOGOUT = "auth.logout"
    TOKEN_REFRESH_REUSE = "auth.refresh_token_reuse"  # noqa: S105  # not a secret
    RECOVERY_USED = "auth.recovery_used"
    RECOVERY_FAILED = "auth.recovery_failed"
    RECOVERY_CODES_GENERATED = "auth.recovery_codes_generated"
    SESSION_REVOKED = "auth.session_revoked"
    PROFILE_UPDATED = "user.profile_updated"
    FAMILY_CREATED = "family.created"
    FAMILY_UPDATED = "family.updated"
    FAMILY_LEFT = "family.left"
    OWNERSHIP_TRANSFERRED = "family.ownership_transferred"
    MEMBER_CREATED = "member.created"
    MEMBER_UPDATED = "member.updated"
    MEMBER_DELETED = "member.deleted"
    MEMBER_VIEWED = "member.viewed"
    INVITATION_CREATED = "invitation.created"
    INVITATION_REVOKED = "invitation.revoked"
    INVITATION_ACCEPTED = "invitation.accepted"
    INVITATION_DECLINED = "invitation.declined"
    ROLE_CHANGED = "access.role_changed"
    ASSIGNMENTS_CHANGED = "access.assignments_changed"
    ACCESS_REVOKED = "access.revoked"
    PERMISSION_DENIED = "access.denied"
    DOCUMENT_UPLOADED = "document.uploaded"
    DOCUMENT_UPLOAD_CANCELLED = "document.upload_cancelled"
    DOCUMENT_VIEWED = "document.viewed"
    DOCUMENT_DOWNLOADED = "document.downloaded"
    DOCUMENT_UPDATED = "document.updated"
    DOCUMENT_DELETED = "document.deleted"
    DOCUMENT_RESTORED = "document.restored"
    DOCUMENT_REPROCESSED = "document.reprocessed"
    EXTRACTION_REVIEWED = "extraction.reviewed"
    FACT_CONFIRMED = "fact.confirmed"
    FACT_RETRACTED = "fact.retracted"


def _values(
    action: str,
    *,
    outcome: str,
    actor_user_id: uuid.UUID | None,
    family_id: uuid.UUID | None,
    target_type: str | None,
    target_id: uuid.UUID | None,
    ip_hash: str | None,
    details: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return {
        "action": action,
        "outcome": outcome,
        "actor_user_id": actor_user_id,
        "family_id": family_id,
        "target_type": target_type,
        "target_id": target_id,
        "ip_hash": ip_hash,
        "request_id": request_id_var.get(),
        "details": dict(details or {}),
    }


async def record(
    session: AsyncSession,
    action: str,
    *,
    outcome: str = "success",
    actor_user_id: uuid.UUID | None = None,
    family_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    ip_hash: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Append an event in the caller's transaction (it commits or rolls back with it)."""
    await session.execute(
        insert(AuditEvent).values(
            **_values(
                action,
                outcome=outcome,
                actor_user_id=actor_user_id,
                family_id=family_id,
                target_type=target_type,
                target_id=target_id,
                ip_hash=ip_hash,
                details=details,
            )
        )
    )


async def record_detached(
    factory: async_sessionmaker[AsyncSession],
    action: str,
    *,
    outcome: str = "failure",
    actor_user_id: uuid.UUID | None = None,
    family_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    ip_hash: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Append an event in its own transaction, so it survives the caller's rollback."""
    try:
        async with factory() as session, session.begin():
            await record(
                session,
                action,
                outcome=outcome,
                actor_user_id=actor_user_id,
                family_id=family_id,
                target_type=target_type,
                target_id=target_id,
                ip_hash=ip_hash,
                details=details,
            )
    except Exception:
        # Never turn an auth failure into a 500; the failure is still logged.
        logger.exception("could not write audit event", extra={"action": action})
