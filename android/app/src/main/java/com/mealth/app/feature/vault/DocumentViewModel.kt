package com.mealth.app.feature.vault

import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.navigation.toRoute
import com.mealth.app.R
import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.UiText
import com.mealth.app.core.common.toUiText
import com.mealth.app.data.repository.FamilyRepository
import com.mealth.app.data.vault.VaultRepository
import com.mealth.app.domain.model.DocumentEdit
import com.mealth.app.domain.model.DocumentHistory
import com.mealth.app.domain.model.MemberProfile
import com.mealth.app.domain.model.VaultDocumentDetail
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import java.io.IOException
import javax.inject.Inject
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

sealed interface PreviewState {
    data object Idle : PreviewState
    data object Loading : PreviewState
    data object Failed : PreviewState
    data object Unsupported : PreviewState
    data class Ready(val page: Int, val pageCount: Int, val bitmap: Bitmap) : PreviewState
}

data class DocumentUiState(
    val isLoading: Boolean = true,
    val detail: VaultDocumentDetail? = null,
    val members: List<MemberProfile> = emptyList(),
    val history: DocumentHistory? = null,
    val preview: PreviewState = PreviewState.Idle,
    val isWorking: Boolean = false,
    val message: UiText? = null,
    val error: UiText? = null,
    /** The document was deleted from this screen: go back. */
    val closed: Boolean = false,
) {
    val memberName: String? get() = detail?.let { d ->
        members.firstOrNull { it.id == d.document.memberId }?.displayName
    }
}

@HiltViewModel
class DocumentViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    @ApplicationContext private val context: Context,
    private val vault: VaultRepository,
    private val families: FamilyRepository,
) : ViewModel() {
    private val route = savedStateHandle.toRoute<DocumentRoute>()
    val familyId: String = route.familyId
    private val documentId: String = route.documentId

    private val mutableState = MutableStateFlow(DocumentUiState())
    val uiState: StateFlow<DocumentUiState> = mutableState.asStateFlow()

    private var preview: PreviewDocument? = null
    private var pollJob: Job? = null

    init {
        PreviewDocument.clearCache(context.cacheDir)
        load()
        viewModelScope.launch {
            (families.members(familyId) as? AppResult.Success)?.let { members ->
                mutableState.update { it.copy(members = members.value) }
            }
        }
    }

    fun load() {
        viewModelScope.launch {
            val history = async { vault.history(familyId, documentId) }
            when (val detail = vault.detail(familyId, documentId)) {
                is AppResult.Failure -> mutableState.update {
                    it.copy(isLoading = false, error = detail.error.toUiText())
                }
                is AppResult.Success -> {
                    mutableState.update {
                        it.copy(
                            isLoading = false,
                            error = null,
                            detail = detail.value,
                            history = (history.await() as? AppResult.Success)?.value ?: it.history,
                        )
                    }
                    if (mutableState.value.preview == PreviewState.Idle && !detail.value.deleted) openPreview()
                    schedulePoll()
                }
            }
        }
    }

    fun openPreview() {
        val detail = mutableState.value.detail ?: return
        mutableState.update { it.copy(preview = PreviewState.Loading) }
        viewModelScope.launch {
            when (val bytes = vault.original(familyId, documentId)) {
                is AppResult.Failure -> mutableState.update { it.copy(preview = PreviewState.Failed) }
                is AppResult.Success -> {
                    val opened = withContext(Dispatchers.IO) {
                        runCatching { PreviewDocument.open(bytes.value, detail.document.contentType, context.cacheDir) }
                            .getOrNull()
                    }
                    if (opened == null) {
                        val unsupported = detail.document.contentType.startsWith("image/heic") ||
                            detail.document.contentType.startsWith("image/heif")
                        mutableState.update {
                            it.copy(preview = if (unsupported) PreviewState.Unsupported else PreviewState.Failed)
                        }
                    } else {
                        preview?.close()
                        preview = opened
                        showPage(0)
                    }
                }
            }
        }
    }

    fun showPage(page: Int) {
        val document = preview ?: return
        viewModelScope.launch {
            val bitmap = withContext(Dispatchers.Default) { document.render(page, PAGE_WIDTH) } ?: return@launch
            mutableState.update { it.copy(preview = PreviewState.Ready(page, document.pageCount, bitmap)) }
        }
    }

    fun edit(edit: DocumentEdit) = mutate { detail ->
        vault.update(familyId, detail.document, edit)
    }

    fun setTags(tags: List<String>) {
        mutableState.update { it.copy(isWorking = true) }
        viewModelScope.launch {
            when (val result = vault.setTags(familyId, documentId, tags)) {
                is AppResult.Failure -> fail(result.error)
                is AppResult.Success -> {
                    mutableState.update { state ->
                        state.copy(
                            isWorking = false,
                            message = UiText.Res(R.string.doc_saved),
                            detail = state.detail?.let { it.copy(document = it.document.copy(tags = result.value)) },
                        )
                    }
                    refreshHistory()
                }
            }
        }
    }

    fun delete() {
        mutableState.update { it.copy(isWorking = true) }
        viewModelScope.launch {
            when (val result = vault.delete(familyId, documentId)) {
                is AppResult.Failure -> fail(result.error)
                is AppResult.Success -> mutableState.update { it.copy(isWorking = false, closed = true) }
            }
        }
    }

    fun restore() = mutate({ vault.restore(familyId, documentId) }, R.string.doc_saved)

    fun reprocess() = mutate({ vault.reprocess(familyId, documentId) }, R.string.doc_reprocess_started)

    /** Writes the original file to a location the user picked through the system file picker. */
    fun saveCopy(target: Uri) {
        mutableState.update { it.copy(isWorking = true) }
        viewModelScope.launch {
            when (val bytes = vault.original(familyId, documentId)) {
                is AppResult.Failure -> fail(bytes.error)
                is AppResult.Success -> {
                    val written = withContext(Dispatchers.IO) {
                        try {
                            context.contentResolver.openOutputStream(target, "w")?.use { it.write(bytes.value) } != null
                        } catch (exception: IOException) {
                            false
                        } catch (exception: SecurityException) {
                            false
                        }
                    }
                    mutableState.update {
                        it.copy(
                            isWorking = false,
                            message = UiText.Res(if (written) R.string.doc_downloaded else R.string.doc_preview_failed),
                        )
                    }
                }
            }
        }
    }

    fun messageShown() = mutableState.update { it.copy(message = null) }

    private fun mutate(change: suspend (VaultDocumentDetail) -> AppResult<VaultDocumentDetail>) =
        mutate({ mutableState.value.detail?.let { change(it) } }, R.string.doc_saved)

    private fun mutate(change: suspend () -> AppResult<VaultDocumentDetail>?, success: Int) {
        mutableState.update { it.copy(isWorking = true) }
        viewModelScope.launch {
            when (val result = change()) {
                null -> mutableState.update { it.copy(isWorking = false) }
                is AppResult.Failure -> fail(result.error)
                is AppResult.Success -> {
                    mutableState.update {
                        it.copy(isWorking = false, detail = result.value, message = UiText.Res(success))
                    }
                    refreshHistory()
                    schedulePoll()
                }
            }
        }
    }

    private suspend fun refreshHistory() {
        (vault.history(familyId, documentId) as? AppResult.Success)?.let { history ->
            mutableState.update { it.copy(history = history.value) }
        }
    }

    private fun fail(error: AppError) {
        val conflict = error is AppError.Server && error.httpStatus == 409 && error.code == "version_conflict"
        mutableState.update {
            it.copy(isWorking = false, message = if (conflict) UiText.Res(R.string.doc_conflict) else error.toUiText())
        }
        if (conflict) load()
    }

    /** While the document is being read, refresh its state now and then. */
    private fun schedulePoll() {
        pollJob?.cancel()
        if (mutableState.value.detail?.document?.state?.isWorking != true) return
        pollJob = viewModelScope.launch {
            delay(POLL_MS)
            load()
        }
    }

    override fun onCleared() {
        preview?.close()
        preview = null
        PreviewDocument.clearCache(context.cacheDir)
    }

    private companion object {
        const val PAGE_WIDTH = 1440
        const val POLL_MS = 4_000L
    }
}
