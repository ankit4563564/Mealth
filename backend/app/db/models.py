"""Import every model here so Alembic autogeneration sees the full metadata."""

from app.db.base import Base
from app.modules.audit.models import AuditEvent
from app.modules.auth.models import (
    AuthRateEvent,
    AuthSession,
    OtpChallenge,
    RecoveryCode,
    RefreshToken,
    User,
    UserIdentity,
)
from app.modules.families.models import (
    CaregiverAssignment,
    Family,
    FamilyInvitation,
    FamilyMember,
    FamilyMembership,
)
from app.workers.models import BackgroundJob

__all__ = [
    "AuditEvent",
    "AuthRateEvent",
    "AuthSession",
    "BackgroundJob",
    "Base",
    "CaregiverAssignment",
    "Family",
    "FamilyInvitation",
    "FamilyMember",
    "FamilyMembership",
    "OtpChallenge",
    "RecoveryCode",
    "RefreshToken",
    "User",
    "UserIdentity",
]
