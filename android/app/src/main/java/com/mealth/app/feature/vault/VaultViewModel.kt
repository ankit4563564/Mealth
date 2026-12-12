package com.mealth.app.feature.vault

import android.net.Uri
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.R
import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.UiText
import com.mealth.app.core.common.toUiText
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.data.repository.FamilyRepository
import com.mealth.app.data.vault.PendingUpload
import com.mealth.app.data.vault.SkipReason
import com.mealth.app.data.vault.UploadManager
import com.mealth.app.data.vault.UploadRequest
import com.mealth.app.data.vault.VaultRepository
import com.mealth.app.domain.model.DocumentCategory
import com.mealth.app.domain.model.DocumentQuery
import com.mealth.app.domain.model.DocumentSort
import com.mealth.app.domain.model.FamilyDetail
import com.mealth.app.domain.model.MemberProfile
import com.mealth.app.domain.model.VaultDocument
import com.mealth.app.domain.model.VaultOverview
import com.mealth.app.domain.model.VaultPermissions
import dagger.hilt.android.lifecycle.HiltViewModel
import java.io.File
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class VaultUiState(
    val isLoading: Boolean = true,
    val isOffline: Boolean = false,
    val family: FamilyDetail? = null,
    val members: List<MemberProfile> = emptyList(),
    val query: DocumentQuery = DocumentQuery(),
    val overview: VaultOverview? = null,
    val documents: List<VaultDocument> = emptyList(),
    val nextCursor: String? = null,
    val isLoadingMore: Boolean = false,
    val uploads: List<PendingUpload> = emptyList(),
    val message: UiText? = null,
    val error: UiText? = null,
) {
    val noFamily: Boolean get() = !isLoading && family == null && !isOffline
    val canUpload: Boolean get() = family?.can(VaultPermissions.UPLOAD) == true && members.isNotEmpty()
    val memberNames: Map<String, String> get() = members.associate { it.id to it.displayName }
}

@HiltViewModel
class VaultViewModel @Inject constructor(
    private val families: FamilyRepository,
    private val auth: AuthRepository,
    private val vault: VaultRepository,
    private val uploads: UploadManager,
) : ViewModel() {
    private val mutableState = MutableStateFlow(VaultUiState())
    val uiState: StateFlow<VaultUiState> = mutableState.asStateFlow()

    private var listJob: Job? = null
    private var uploadsJob: Job? = null
    private var pollJob: Job? = null

    init {
        refresh()
    }

    fun refresh() {
        viewModelScope.launch {
            mutableState.update { it.copy(isLoading = it.family == null, error = null) }
            val familyId = when (val list = families.refreshFamilies()) {
                is AppResult.Failure -> {
                    fail(list.error)
                    return@launch
                }
                is AppResult.Success -> {
                    val active = (auth.me() as? AppResult.Success)?.value?.activeFamilyId
                    list.value.firstOrNull { it.id == active }?.id ?: list.value.firstOrNull()?.id
                }
            }
            if (familyId == null) {
                mutableState.update { it.copy(isLoading = false, family = null) }
                return@launch
            }
            val detail = async { families.detail(familyId) }
            val members = async { families.members(familyId) }
            val family = when (val result = detail.await()) {
                is AppResult.Failure -> {
                    fail(result.error)
                    return@launch
                }
                is AppResult.Success -> result.value
            }
            val profiles = (members.await() as? AppResult.Success)?.value.orEmpty()
            mutableState.update { it.copy(family = family, members = profiles, isOffline = false) }
            observeUploads(family.id)
            reload()
        }
    }

    fun selectMember(memberId: String?) = setQuery { it.copy(memberId = memberId) }

    fun search(text: String) {
        mutableState.update { it.copy(query = it.query.copy(text = text)) }
        listJob?.cancel()
        listJob = viewModelScope.launch {
            delay(SEARCH_DEBOUNCE_MS)
            load()
        }
    }

    fun filterCategory(category: DocumentCategory?) = setQuery { it.copy(category = category) }

    fun filterTag(tag: String?) = setQuery { it.copy(tag = tag) }

    fun sort(sort: DocumentSort) = setQuery { it.copy(sort = sort) }

    fun toggleNeedsAttention() = setQuery { it.copy(needsAttention = !it.needsAttention) }

    fun clearFilters() = setQuery { DocumentQuery(memberId = it.memberId, sort = it.sort) }

    fun loadMore() {
        val state = mutableState.value
        val family = state.family ?: return
        val cursor = state.nextCursor ?: return
        if (state.isLoadingMore) return
        mutableState.update { it.copy(isLoadingMore = true) }
        viewModelScope.launch {
            when (val page = vault.documents(family.id, state.query, cursor)) {
                is AppResult.Success -> mutableState.update {
                    it.copy(
                        documents = it.documents + page.value.documents,
                        nextCursor = page.value.nextCursor,
                        isLoadingMore = false,
                    )
                }
                is AppResult.Failure -> mutableState.update {
                    it.copy(isLoadingMore = false, error = page.error.toUiText())
                }
            }
        }
    }

    fun upload(memberId: String, category: DocumentCategory?, uris: List<Uri>) {
        val family = mutableState.value.family ?: return
        if (uris.isEmpty()) return
        viewModelScope.launch {
            val skipped = uploads.enqueue(UploadRequest(family.id, memberId, category?.wire), uris)
            val queued = uris.size - skipped.size
            val message = when {
                skipped.isEmpty() -> UiText.Plural(R.plurals.vault_uploads_queued, queued)
                skipped.size == 1 -> UiText.Res(skipped.first().reason.messageRes(), listOf(skipped.first().name))
                else -> UiText.Plural(R.plurals.vault_uploads_skipped, skipped.size)
            }
            mutableState.update { it.copy(message = message) }
        }
    }

    /** A camera photo was taken (or the camera was closed without one). */
    fun photoTaken(memberId: String, category: DocumentCategory?, file: File, uri: Uri, success: Boolean) {
        if (success && file.length() > 0) upload(memberId, category, listOf(uri)) else file.delete()
    }

    fun newCameraFile(): File = uploads.newCameraFile()

    fun retryUpload(id: String) = viewModelScope.launch { uploads.retry(id) }

    fun cancelUpload(id: String) = viewModelScope.launch { uploads.cancel(id) }

    fun uploadAnyway(id: String) = viewModelScope.launch { uploads.uploadAnyway(id) }

    fun messageShown() = mutableState.update { it.copy(message = null) }

    private fun setQuery(change: (DocumentQuery) -> DocumentQuery) {
        mutableState.update { it.copy(query = change(it.query)) }
        reload()
    }

    private fun reload() {
        listJob?.cancel()
        listJob = viewModelScope.launch { load() }
    }

    private suspend fun load() {
        val state = mutableState.value
        val family = state.family ?: return
        val overview = viewModelScope.async { vault.overview(family.id, state.query.memberId) }
        val page = vault.documents(family.id, state.query)
        when (page) {
            is AppResult.Failure -> fail(page.error)
            is AppResult.Success -> mutableState.update {
                it.copy(
                    isLoading = false,
                    isOffline = false,
                    documents = page.value.documents,
                    nextCursor = page.value.nextCursor,
                    overview = (overview.await() as? AppResult.Success)?.value ?: it.overview,
                )
            }
        }
        schedulePoll()
    }

    /** While documents are being read, check back now and then so progress shows by itself. */
    private fun schedulePoll() {
        pollJob?.cancel()
        val working = mutableState.value.documents.any { it.state.isWorking } ||
            (mutableState.value.overview?.processing ?: 0) > 0
        if (!working) return
        pollJob = viewModelScope.launch {
            delay(POLL_MS)
            load()
        }
    }

    private fun observeUploads(familyId: String) {
        uploadsJob?.cancel()
        uploadsJob = viewModelScope.launch {
            var previous = emptySet<String>()
            uploads.observe(familyId).collect { list ->
                val current = list.map { it.id }.toSet()
                mutableState.update { it.copy(uploads = list) }
                // An upload disappeared from the queue: it finished, so the list changed.
                if ((previous - current).isNotEmpty()) reload()
                previous = current
            }
        }
    }

    private fun fail(error: AppError) {
        val offline = error == AppError.Network || error == AppError.Timeout
        mutableState.update {
            it.copy(isLoading = false, isOffline = offline, error = if (offline) null else error.toUiText())
        }
    }

    private companion object {
        const val SEARCH_DEBOUNCE_MS = 300L
        const val POLL_MS = 4_000L
    }
}

fun SkipReason.messageRes(): Int = when (this) {
    SkipReason.UNSUPPORTED_TYPE -> R.string.vault_skip_type
    SkipReason.TOO_LARGE -> R.string.vault_skip_large
    SkipReason.EMPTY -> R.string.vault_skip_empty
    SkipReason.UNREADABLE -> R.string.vault_skip_unreadable
}
