package com.mealth.app.data.repository

import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.map
import com.mealth.app.core.database.CachedFamilyEntity
import com.mealth.app.core.database.LocalDatabase
import com.mealth.app.core.network.apiCall
import com.mealth.app.data.remote.MealthApi
import com.mealth.app.data.remote.dto.ActiveFamilyDto
import com.mealth.app.data.remote.dto.FamilyDetailDto
import com.mealth.app.data.remote.dto.FamilyNameDto
import com.mealth.app.data.remote.dto.InvitationCreateDto
import com.mealth.app.data.remote.dto.InvitationDto
import com.mealth.app.data.remote.dto.MemberCreateDto
import com.mealth.app.data.remote.dto.MembershipDto
import com.mealth.app.data.remote.dto.MembershipUpdateDto
import com.mealth.app.data.remote.dto.TransferOwnershipDto
import com.mealth.app.domain.model.FamilyAccessEntry
import com.mealth.app.domain.model.FamilyDetail
import com.mealth.app.domain.model.FamilyRole
import com.mealth.app.domain.model.FamilySummary
import com.mealth.app.domain.model.Invitation
import com.mealth.app.domain.model.MemberProfile
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.serialization.json.Json

/**
 * Families and access management. The family list is mirrored into the encrypted local
 * database so it is available offline; everything else is fetched on demand because the
 * server is the authority on who may see what.
 */
@Singleton
class FamilyRepository @Inject constructor(
    private val api: MealthApi,
    private val json: Json,
    private val database: LocalDatabase,
) {
    suspend fun cachedFamilies(): List<FamilySummary> = database.get().familyCacheDao().all().map {
        FamilySummary(it.id, it.name, FamilyRole.from(it.role), it.memberCount)
    }

    suspend fun refreshFamilies(): AppResult<List<FamilySummary>> {
        val result = apiCall(json) {
            api.families().map { FamilySummary(it.id, it.name, FamilyRole.from(it.role), it.memberCount) }
        }
        if (result is AppResult.Success) {
            database.get().familyCacheDao().replaceAll(
                result.value.mapIndexed { index, f ->
                    CachedFamilyEntity(f.id, f.name, f.role.wire, f.memberCount, index)
                },
            )
        }
        return result
    }

    suspend fun create(name: String): AppResult<FamilyDetail> =
        apiCall(json) { api.createFamily(FamilyNameDto(name.trim())).toDomain() }

    suspend fun detail(familyId: String): AppResult<FamilyDetail> = apiCall(json) { api.family(familyId).toDomain() }

    suspend fun setActive(familyId: String?): AppResult<Unit> =
        apiCall(json) { api.setActiveFamily(ActiveFamilyDto(familyId)) }.map { }

    suspend fun members(familyId: String): AppResult<List<MemberProfile>> = apiCall(json) {
        api.members(familyId).map { MemberProfile(it.id, it.displayName, it.relationship) }
    }

    suspend fun addMember(familyId: String, name: String, relationship: String?): AppResult<MemberProfile> =
        apiCall(json) {
            api.createMember(familyId, MemberCreateDto(name.trim(), relationship?.trim()?.ifBlank { null }))
                .let { MemberProfile(it.id, it.displayName, it.relationship) }
        }

    suspend fun access(familyId: String): AppResult<List<FamilyAccessEntry>> =
        apiCall(json) { api.memberships(familyId).map { it.toDomain() } }

    suspend fun changeRole(familyId: String, membershipId: String, role: FamilyRole): AppResult<FamilyAccessEntry> =
        apiCall(json) { api.updateMembership(familyId, membershipId, MembershipUpdateDto(role = role.wire)).toDomain() }

    suspend fun assign(familyId: String, membershipId: String, memberIds: List<String>): AppResult<FamilyAccessEntry> =
        apiCall(json) {
            api.updateMembership(familyId, membershipId, MembershipUpdateDto(assignedMemberIds = memberIds)).toDomain()
        }

    suspend fun revokeAccess(familyId: String, membershipId: String): AppResult<Unit> =
        apiCall(json) { api.revokeMembership(familyId, membershipId) }

    suspend fun transferOwnership(familyId: String, userId: String): AppResult<FamilyDetail> =
        apiCall(json) { api.transferOwnership(familyId, TransferOwnershipDto(userId)).toDomain() }

    suspend fun leave(familyId: String): AppResult<Unit> = apiCall(json) { api.leaveFamily(familyId) }

    suspend fun invite(
        familyId: String,
        identifier: String,
        role: FamilyRole,
        memberIds: List<String>,
    ): AppResult<Invitation> =
        apiCall(json) { api.invite(familyId, InvitationCreateDto(identifier.trim(), role.wire, memberIds)).toDomain() }

    suspend fun sentInvitations(familyId: String): AppResult<List<Invitation>> =
        apiCall(json) { api.familyInvitations(familyId).map { it.toDomain() } }

    suspend fun cancelInvitation(familyId: String, invitationId: String): AppResult<Unit> =
        apiCall(json) { api.revokeInvitation(familyId, invitationId) }

    suspend fun myInvitations(): AppResult<List<Invitation>> = apiCall(json) {
        api.myInvitations().map { it.toDomain() }
    }

    suspend fun accept(invitationId: String): AppResult<Invitation> =
        apiCall(json) { api.acceptInvitation(invitationId).toDomain() }

    suspend fun decline(invitationId: String): AppResult<Invitation> =
        apiCall(json) { api.declineInvitation(invitationId).toDomain() }
}

private fun FamilyDetailDto.toDomain() = FamilyDetail(id, name, FamilyRole.from(role), memberCount, permissions.toSet())

private fun MembershipDto.toDomain() =
    FamilyAccessEntry(id, userId, displayName, FamilyRole.from(role), assignedMemberIds, isYou)

private fun InvitationDto.toDomain() =
    Invitation(id, familyId, familyName, inviterName, FamilyRole.from(role), identifierMasked, status)
