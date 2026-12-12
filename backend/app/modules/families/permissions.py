"""Family roles and the permissions each one grants.

This table is the single source of truth: the API enforces it on every endpoint, the
API exposes it (``GET /families/{id}`` returns the caller's permissions) so the Android
app can shape its UI, and PostgreSQL row-level security enforces the same boundaries
for the tables that exist today. See docs/security/ACCESS_CONTROL.md.
"""

from __future__ import annotations

from enum import StrEnum


class FamilyRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    CAREGIVER = "caregiver"
    MEMBER = "member"


class Permission(StrEnum):
    FAMILY_READ = "family.read"
    FAMILY_UPDATE = "family.update"
    FAMILY_TRANSFER_OWNERSHIP = "family.transfer_ownership"
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    RECORDS_READ = "records.read"
    RECORDS_UPLOAD = "records.upload"
    RECORDS_EDIT = "records.edit"
    RECORDS_DELETE = "records.delete"
    RECORDS_SHARE = "records.share"
    INVITATIONS_MANAGE = "invitations.manage"
    ACCESS_MANAGE = "access.manage"
    AUDIT_READ = "audit.read"


_ALL = frozenset(Permission)

ROLE_PERMISSIONS: dict[FamilyRole, frozenset[Permission]] = {
    FamilyRole.OWNER: _ALL,
    FamilyRole.ADMIN: _ALL - {Permission.FAMILY_TRANSFER_OWNERSHIP},
    # Caregivers act only for the family members assigned to them; member-level
    # permissions below are additionally scoped to those assignments.
    FamilyRole.CAREGIVER: frozenset(
        {
            Permission.FAMILY_READ,
            Permission.MEMBERS_READ,
            Permission.RECORDS_READ,
            Permission.RECORDS_UPLOAD,
            Permission.RECORDS_EDIT,
        }
    ),
    FamilyRole.MEMBER: frozenset(
        {
            Permission.FAMILY_READ,
            Permission.MEMBERS_READ,
            Permission.RECORDS_READ,
            Permission.RECORDS_UPLOAD,
            Permission.RECORDS_EDIT,
        }
    ),
}

# Roles a manager may grant, invite or revoke. Nobody is ever invited or promoted
# to owner: ownership only moves through an explicit transfer by the current owner.
MANAGEABLE_ROLES: dict[FamilyRole, frozenset[FamilyRole]] = {
    FamilyRole.OWNER: frozenset({FamilyRole.ADMIN, FamilyRole.CAREGIVER, FamilyRole.MEMBER}),
    FamilyRole.ADMIN: frozenset({FamilyRole.CAREGIVER, FamilyRole.MEMBER}),
    FamilyRole.CAREGIVER: frozenset(),
    FamilyRole.MEMBER: frozenset(),
}


def has_permission(role: FamilyRole, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]


def can_manage(actor: FamilyRole, target: FamilyRole) -> bool:
    return target in MANAGEABLE_ROLES[actor]


def is_member_scoped(role: FamilyRole) -> bool:
    """True when the role's member and record permissions apply only to assigned members."""
    return role is FamilyRole.CAREGIVER
