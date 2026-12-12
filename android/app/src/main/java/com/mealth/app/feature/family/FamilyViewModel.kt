package com.mealth.app.feature.family

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.R
import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.UiText
import com.mealth.app.core.common.toUiText
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.data.repository.FamilyRepository
import com.mealth.app.domain.model.FamilyAccessEntry
import com.mealth.app.domain.model.FamilyDetail
import com.mealth.app.domain.model.FamilyRole
import com.mealth.app.domain.model.FamilySummary
import com.mealth.app.domain.model.Invitation
import com.mealth.app.domain.model.MemberProfile
import com.mealth.app.domain.model.Permissions
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** The family currently shown, with everything the caller is allowed to see about it. */
data class ActiveFamily(
    val detail: FamilyDetail,
    val profiles: List<MemberProfile>,
    val people: List<FamilyAccessEntry>,
    val sentInvitations: List<Invitation>,
) {
    val canManageProfiles: Boolean get() = detail.can(Permissions.MEMBERS_MANAGE)
    val canInvite: Boolean get() = detail.can(Permissions.INVITATIONS_MANAGE)
    val canManageAccess: Boolean get() = detail.can(Permissions.ACCESS_MANAGE)
    val canTransfer: Boolean get() = detail.can(Permissions.TRANSFER_OWNERSHIP)

    /** Whether the caller may change [entry]'s access (never their own, never the owner). */
    fun canManage(entry: FamilyAccessEntry): Boolean =
        canManageAccess && !entry.isYou && entry.role in FamilyRole.assignableBy(detail.role)
}

data class FamilyUiState(
    val isLoading: Boolean = true,
    val isOffline: Boolean = false,
    val families: List<FamilySummary> = emptyList(),
    val active: ActiveFamily? = null,
    val pendingInvitations: List<Invitation> = emptyList(),
    val isWorking: Boolean = false,
    val message: UiText? = null,
    val error: UiText? = null,
) {
    val hasNoFamily: Boolean get() = !isLoading && families.isEmpty()
}

@HiltViewModel
class FamilyViewModel @Inject constructor(private val families: FamilyRepository, private val auth: AuthRepository) :
    ViewModel() {
    private val mutableState = MutableStateFlow(FamilyUiState())
    val uiState: StateFlow<FamilyUiState> = mutableState.asStateFlow()

    init {
        refresh()
    }

    fun refresh(preferFamilyId: String? = null) {
        viewModelScope.launch {
            val cached = families.cachedFamilies()
            if (cached.isNotEmpty()) mutableState.update { it.copy(families = cached) }
            val invitations = async { families.myInvitations() }
            val me = async { auth.me() }
            when (val list = families.refreshFamilies()) {
                is AppResult.Failure -> mutableState.update {
                    it.copy(
                        isLoading = false,
                        isOffline = list.error.isConnectivity(),
                        error = list.error.unlessOffline(),
                    )
                }
                is AppResult.Success -> {
                    val activeId = preferFamilyId
                        ?: (me.await() as? AppResult.Success)?.value?.activeFamilyId
                        ?: mutableState.value.active?.detail?.id
                    val chosen = list.value.firstOrNull { it.id == activeId } ?: list.value.firstOrNull()
                    mutableState.update {
                        it.copy(
                            families = list.value,
                            isOffline = false,
                            pendingInvitations = (invitations.await() as? AppResult.Success)?.value.orEmpty(),
                        )
                    }
                    if (chosen == null) {
                        mutableState.update { it.copy(isLoading = false, active = null) }
                    } else {
                        loadFamily(chosen.id)
                    }
                }
            }
        }
    }

    private suspend fun loadFamily(familyId: String) {
        val detail = when (val result = families.detail(familyId)) {
            is AppResult.Success -> result.value
            is AppResult.Failure -> {
                mutableState.update { it.copy(isLoading = false, error = result.error.toUiText()) }
                return
            }
        }
        val profiles = families.members(familyId)
        val people = families.access(familyId)
        val sent = if (detail.can(Permissions.INVITATIONS_MANAGE)) families.sentInvitations(familyId) else null
        mutableState.update {
            it.copy(
                isLoading = false,
                active = ActiveFamily(
                    detail = detail,
                    profiles = (profiles as? AppResult.Success)?.value.orEmpty(),
                    people = (people as? AppResult.Success)?.value.orEmpty(),
                    sentInvitations = (sent as? AppResult.Success)?.value.orEmpty().filter { inv ->
                        inv.status ==
                            "pending"
                    },
                ),
            )
        }
    }

    fun switchTo(familyId: String) = act {
        families.setActive(familyId).onSuccess { refresh(preferFamilyId = familyId) }
    }

    fun createFamily(name: String) = act {
        families.create(name).onSuccess { created -> refresh(preferFamilyId = created.id) }
    }

    fun accept(invitation: Invitation) = act {
        families.accept(invitation.id).onSuccess { refresh(preferFamilyId = invitation.familyId) }
    }

    fun decline(invitation: Invitation) = act { families.decline(invitation.id).onSuccess { refresh() } }

    fun addProfile(name: String, relationship: String?) = withActive { family ->
        families.addMember(family, name, relationship).onSuccess { refresh(family) }
    }

    fun invite(identifier: String, role: FamilyRole, memberIds: List<String>) = withActive { family ->
        families.invite(family, identifier, role, memberIds).onSuccess { invitation ->
            mutableState.update { it.copy(message = UiText.Res(R.string.invite_sent, listOf(invitation.addressee))) }
            refresh(family)
        }
    }

    fun cancelInvitation(invitation: Invitation) = withActive { family ->
        families.cancelInvitation(family, invitation.id).onSuccess { refresh(family) }
    }

    fun changeRole(entry: FamilyAccessEntry, role: FamilyRole) = withActive { family ->
        families.changeRole(family, entry.membershipId, role).onSuccess { refresh(family) }
    }

    fun assign(entry: FamilyAccessEntry, memberIds: List<String>) = withActive { family ->
        families.assign(family, entry.membershipId, memberIds).onSuccess { refresh(family) }
    }

    fun revoke(entry: FamilyAccessEntry) = withActive { family ->
        families.revokeAccess(family, entry.membershipId).onSuccess { refresh(family) }
    }

    fun makeOwner(entry: FamilyAccessEntry) = withActive { family ->
        families.transferOwnership(family, entry.userId).onSuccess { refresh(family) }
    }

    fun leave() = withActive { family ->
        families.leave(family).onSuccess { refresh() }
    }

    fun dismissMessage() = mutableState.update { it.copy(message = null, error = null) }

    private fun withActive(block: suspend (String) -> AppResult<*>) {
        val familyId = mutableState.value.active?.detail?.id ?: return
        act { block(familyId) }
    }

    private fun act(block: suspend () -> AppResult<*>) {
        if (mutableState.value.isWorking) return
        mutableState.update { it.copy(isWorking = true, error = null, message = null) }
        viewModelScope.launch {
            val result = block()
            mutableState.update {
                it.copy(isWorking = false, error = (result as? AppResult.Failure)?.error?.toUiText())
            }
        }
    }

    private inline fun <T> AppResult<T>.onSuccess(action: (T) -> Unit): AppResult<T> {
        if (this is AppResult.Success) action(value)
        return this
    }

    private fun AppError.isConnectivity() = this == AppError.Network || this == AppError.Timeout

    private fun AppError.unlessOffline(): UiText? = if (isConnectivity()) null else toUiText()
}
