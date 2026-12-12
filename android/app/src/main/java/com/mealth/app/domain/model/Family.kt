package com.mealth.app.domain.model

/** Family roles, mirroring the server's permission table (docs/security/ACCESS_CONTROL.md). */
enum class FamilyRole(val wire: String) {
    OWNER("owner"),
    ADMIN("admin"),
    CAREGIVER("caregiver"),
    MEMBER("member"),
    ;

    companion object {
        fun from(wire: String): FamilyRole = entries.firstOrNull { it.wire == wire } ?: MEMBER

        /** Roles a person in [actor] may grant or invite. Ownership is only transferred. */
        fun assignableBy(actor: FamilyRole): List<FamilyRole> = when (actor) {
            OWNER -> listOf(ADMIN, CAREGIVER, MEMBER)
            ADMIN -> listOf(CAREGIVER, MEMBER)
            CAREGIVER, MEMBER -> emptyList()
        }
    }
}

object Permissions {
    const val FAMILY_UPDATE = "family.update"
    const val TRANSFER_OWNERSHIP = "family.transfer_ownership"
    const val MEMBERS_MANAGE = "members.manage"
    const val INVITATIONS_MANAGE = "invitations.manage"
    const val ACCESS_MANAGE = "access.manage"
}

data class FamilySummary(val id: String, val name: String, val role: FamilyRole, val memberCount: Int)

data class FamilyDetail(
    val id: String,
    val name: String,
    val role: FamilyRole,
    val memberCount: Int,
    val permissions: Set<String>,
) {
    fun can(permission: String): Boolean = permission in permissions
}

data class MemberProfile(val id: String, val displayName: String, val relationship: String?)

data class FamilyAccessEntry(
    val membershipId: String,
    val userId: String,
    val displayName: String?,
    val role: FamilyRole,
    val assignedMemberIds: List<String>,
    val isYou: Boolean,
)

data class Invitation(
    val id: String,
    val familyId: String,
    val familyName: String,
    val inviterName: String,
    val role: FamilyRole,
    val addressee: String,
    val status: String,
)

data class OtpChallenge(
    val challengeId: String,
    val channel: String,
    val destinationMasked: String,
    val expiresInSeconds: Int,
    val resendAvailableInSeconds: Int,
)

data class UserProfile(
    val id: String,
    val displayName: String?,
    val activeFamilyId: String?,
    val identities: List<String>,
)

data class DeviceSession(val id: String, val name: String, val lastActiveAt: String, val current: Boolean)
