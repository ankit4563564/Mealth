package com.mealth.app.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class FamilyNameDto(val name: String)

@Serializable
data class FamilySummaryDto(
    val id: String,
    val name: String,
    val role: String,
    @SerialName("member_count") val memberCount: Int,
)

@Serializable
data class FamilyDetailDto(
    val id: String,
    val name: String,
    val role: String,
    @SerialName("member_count") val memberCount: Int,
    val permissions: List<String>,
    @SerialName("is_active") val isActive: Boolean,
)

@Serializable
data class TransferOwnershipDto(@SerialName("new_owner_user_id") val newOwnerUserId: String)

@Serializable
data class MemberDto(
    val id: String,
    @SerialName("display_name") val displayName: String,
    val relationship: String? = null,
    @SerialName("date_of_birth") val dateOfBirth: String? = null,
    @SerialName("linked_user_id") val linkedUserId: String? = null,
    val version: Int,
)

@Serializable
data class MemberCreateDto(@SerialName("display_name") val displayName: String, val relationship: String? = null)

@Serializable
data class MembershipDto(
    val id: String,
    @SerialName("user_id") val userId: String,
    @SerialName("display_name") val displayName: String? = null,
    val role: String,
    @SerialName("assigned_member_ids") val assignedMemberIds: List<String> = emptyList(),
    @SerialName("is_you") val isYou: Boolean,
)

@Serializable
data class MembershipUpdateDto(
    val role: String? = null,
    @SerialName("assigned_member_ids") val assignedMemberIds: List<String>? = null,
)

@Serializable
data class InvitationCreateDto(
    val identifier: String,
    val role: String,
    @SerialName("member_ids") val memberIds: List<String> = emptyList(),
)

@Serializable
data class InvitationDto(
    val id: String,
    @SerialName("family_id") val familyId: String,
    @SerialName("family_name") val familyName: String,
    @SerialName("inviter_name") val inviterName: String,
    val role: String,
    @SerialName("identifier_masked") val identifierMasked: String,
    val status: String,
    @SerialName("expires_at") val expiresAt: String,
)
