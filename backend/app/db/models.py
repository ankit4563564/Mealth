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
from app.modules.vault.models import (
    ConfirmedFact,
    DocumentClassification,
    DocumentEvent,
    DocumentPage,
    DocumentTag,
    DocumentVersion,
    ExtractedField,
    ExtractedItem,
    ExtractionCorrection,
    ExtractionRun,
    MedicalDocument,
    VaultDomainEvent,
)
from app.workers.models import BackgroundJob

__all__ = [
    "AuditEvent",
    "AuthRateEvent",
    "AuthSession",
    "BackgroundJob",
    "Base",
    "CaregiverAssignment",
    "ConfirmedFact",
    "DocumentClassification",
    "DocumentEvent",
    "DocumentPage",
    "DocumentTag",
    "DocumentVersion",
    "ExtractedField",
    "ExtractedItem",
    "ExtractionCorrection",
    "ExtractionRun",
    "Family",
    "FamilyInvitation",
    "FamilyMember",
    "FamilyMembership",
    "MedicalDocument",
    "OtpChallenge",
    "RecoveryCode",
    "RefreshToken",
    "User",
    "UserIdentity",
    "VaultDomainEvent",
]
