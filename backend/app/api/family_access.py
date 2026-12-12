"""Per-family authorization for routes under /families/{family_id}.

The family ID in the path is never trusted: it is resolved against the caller's active
membership, and an unknown family and a family the caller does not belong to both
return 404, so IDs of other families cannot be probed. Permissions are then checked
against the role table in ``app.modules.families.permissions``. PostgreSQL row-level
security enforces the same boundary again underneath.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, status
from sqlalchemy import select

from app.api.auth import CurrentAuth
from app.api.deps import DbSession, Resources
from app.core.errors import ApiError
from app.core.state import AppResources
from app.modules.audit import service as audit
from app.modules.audit.service import AuditAction
from app.modules.families.models import Family, FamilyMembership
from app.modules.families.permissions import FamilyRole, Permission, has_permission


def family_not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "family_not_found", "Family not found.")


@dataclass(frozen=True, slots=True)
class FamilyAccess:
    family_id: uuid.UUID
    user_id: uuid.UUID
    membership_id: uuid.UUID
    role: FamilyRole
    resources: AppResources

    def can(self, permission: Permission) -> bool:
        return has_permission(self.role, permission)

    async def require(self, permission: Permission) -> None:
        if self.can(permission):
            return
        await audit.record_detached(
            self.resources.session_factory,
            AuditAction.PERMISSION_DENIED,
            outcome="denied",
            actor_user_id=self.user_id,
            family_id=self.family_id,
            details={"permission": permission.value, "role": self.role.value},
        )
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "permission_denied",
            "Your role in this family does not allow this.",
        )


async def get_family_access(
    family_id: uuid.UUID, auth: CurrentAuth, session: DbSession, resources: Resources
) -> FamilyAccess:
    row = (
        await session.execute(
            select(FamilyMembership.id, FamilyMembership.role)
            .join(Family, Family.id == FamilyMembership.family_id)
            .where(
                FamilyMembership.family_id == family_id,
                FamilyMembership.user_id == auth.user_id,
                FamilyMembership.status == "active",
                Family.deleted_at.is_(None),
            )
        )
    ).one_or_none()
    if row is None:
        raise family_not_found()
    return FamilyAccess(
        family_id=family_id,
        user_id=auth.user_id,
        membership_id=row.id,
        role=FamilyRole(row.role),
        resources=resources,
    )


CurrentFamily = Annotated[FamilyAccess, Depends(get_family_access)]
