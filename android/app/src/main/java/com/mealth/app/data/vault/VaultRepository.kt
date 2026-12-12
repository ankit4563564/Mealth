package com.mealth.app.data.vault

import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.network.apiCall
import com.mealth.app.data.remote.MealthApi
import com.mealth.app.data.remote.dto.DocumentDetailDto
import com.mealth.app.data.remote.dto.DocumentSummaryDto
import com.mealth.app.data.remote.dto.DocumentUpdateDto
import com.mealth.app.data.remote.dto.TagsUpdateDto
import com.mealth.app.domain.model.DocumentCategory
import com.mealth.app.domain.model.DocumentClassification
import com.mealth.app.domain.model.DocumentEdit
import com.mealth.app.domain.model.DocumentEvent
import com.mealth.app.domain.model.DocumentHistory
import com.mealth.app.domain.model.DocumentLink
import com.mealth.app.domain.model.DocumentPage
import com.mealth.app.domain.model.DocumentQuery
import com.mealth.app.domain.model.DocumentState
import com.mealth.app.domain.model.DocumentVersion
import com.mealth.app.domain.model.VaultDocument
import com.mealth.app.domain.model.VaultDocumentDetail
import com.mealth.app.domain.model.VaultOverview
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Request

/**
 * The medical vault, always read from the server: it is the authority on who may see which
 * document. Document contents are fetched through short-lived signed URLs, held in memory
 * for display and never written to shared storage by this class.
 */
class VaultRepository(private val api: MealthApi, private val storage: OkHttpClient, private val json: Json) {

    suspend fun overview(familyId: String, memberId: String?): AppResult<VaultOverview> = apiCall(json) {
        api.vaultOverview(familyId, memberId).let { dto ->
            VaultOverview(
                total = dto.total,
                byCategory = dto.byCategory,
                needsAttention = dto.needsAttention,
                processing = dto.processing,
                failed = dto.failed,
                recent = dto.recent.map { it.toDomain() },
                attention = dto.attention.map { it.toDomain() },
            )
        }
    }

    suspend fun documents(familyId: String, query: DocumentQuery, cursor: String? = null): AppResult<DocumentPage> =
        apiCall(json) {
            api.documents(
                familyId = familyId,
                memberId = query.memberId,
                category = query.category?.wire,
                tag = query.tag,
                needsAttention = query.needsAttention.takeIf { it },
                query = query.text.trim().ifBlank { null },
                sort = query.sort.wire,
                cursor = cursor,
                limit = PAGE_SIZE,
            ).let { page -> DocumentPage(page.items.map { it.toDomain() }, page.nextCursor) }
        }

    suspend fun detail(familyId: String, documentId: String): AppResult<VaultDocumentDetail> =
        apiCall(json) { api.document(familyId, documentId).toDomain() }

    suspend fun update(familyId: String, document: VaultDocument, edit: DocumentEdit): AppResult<VaultDocumentDetail> =
        apiCall(json) {
            api.updateDocument(
                familyId,
                document.id,
                DocumentUpdateDto(
                    version = document.version,
                    title = edit.title?.trim()?.ifBlank { null },
                    category = edit.category?.wire,
                    documentDate = edit.documentDate,
                    clearDocumentDate = edit.clearDocumentDate,
                    memberId = edit.memberId,
                ),
            ).toDomain()
        }

    suspend fun setTags(familyId: String, documentId: String, tags: List<String>): AppResult<List<String>> =
        apiCall(json) {
            api.setTags(familyId, documentId, TagsUpdateDto(tags.map { it.trim().lowercase() }.distinct()))
        }

    suspend fun delete(familyId: String, documentId: String): AppResult<Unit> =
        apiCall(json) { api.deleteDocument(familyId, documentId) }

    suspend fun restore(familyId: String, documentId: String): AppResult<VaultDocumentDetail> =
        apiCall(json) { api.restoreDocument(familyId, documentId).toDomain() }

    suspend fun reprocess(familyId: String, documentId: String): AppResult<VaultDocumentDetail> =
        apiCall(json) { api.reprocessDocument(familyId, documentId).toDomain() }

    suspend fun history(familyId: String, documentId: String): AppResult<DocumentHistory> = apiCall(json) {
        api.history(familyId, documentId).let { dto ->
            DocumentHistory(
                versions = dto.versions.map {
                    DocumentVersion(it.versionNumber, it.originalFilename, it.sizeBytes, it.uploadStatus, it.createdAt)
                },
                events = dto.events.map { DocumentEvent(it.event, it.at) },
            )
        }
    }

    /** A signed link to the original file (the server records the download). */
    suspend fun downloadLink(familyId: String, documentId: String): AppResult<DocumentLink> = apiCall(json) {
        api.downloadUrl(familyId, documentId).let { DocumentLink(it.url, it.contentType, it.filename) }
    }

    /** Fetches the original file into memory for in-app preview. */
    suspend fun original(familyId: String, documentId: String, maxBytes: Long = PREVIEW_LIMIT): AppResult<ByteArray> =
        when (val link = downloadLink(familyId, documentId)) {
            is AppResult.Failure -> link
            is AppResult.Success -> fetch(link.value.url, maxBytes)
        }

    private suspend fun fetch(url: String, maxBytes: Long): AppResult<ByteArray> = withContext(Dispatchers.IO) {
        try {
            storage.newCall(Request.Builder().url(url).get().build()).execute().use { response ->
                val body = response.body
                when {
                    !response.isSuccessful || body == null -> AppResult.Failure(
                        AppError.Server(response.code, "storage_refused"),
                    )
                    body.contentLength() > maxBytes -> AppResult.Failure(
                        AppError.Server(413, "too_large_to_preview"),
                    )
                    else -> AppResult.Success(body.bytes())
                }
            }
        } catch (exception: CancellationException) {
            throw exception
        } catch (exception: IOException) {
            AppResult.Failure(AppError.Network)
        }
    }

    private companion object {
        const val PAGE_SIZE = 30
        const val PREVIEW_LIMIT = 60L * 1024 * 1024
    }
}

internal fun DocumentSummaryDto.toDomain() = VaultDocument(
    id = id,
    memberId = memberId,
    title = title,
    category = DocumentCategory.from(category),
    categoryConfirmedByUser = categorySource == "user",
    documentDate = documentDate,
    state = DocumentState.from(status, processingStage, searchable),
    contentType = contentType,
    sizeBytes = sizeBytes,
    pageCount = pageCount,
    tags = tags,
    needsReview = needsReview,
    createdAt = createdAt,
    version = version,
)

internal fun DocumentDetailDto.toDomain() = VaultDocumentDetail(
    document = VaultDocument(
        id = id,
        memberId = memberId,
        title = title,
        category = DocumentCategory.from(category),
        categoryConfirmedByUser = categorySource == "user",
        documentDate = documentDate,
        state = DocumentState.from(status, processingStage, searchable),
        contentType = contentType,
        sizeBytes = sizeBytes,
        pageCount = pageCount,
        tags = tags,
        needsReview = needsReview,
        createdAt = createdAt,
        version = version,
    ),
    originalFilename = originalFilename,
    failureMessage = failureMessage,
    classification = classification?.let {
        DocumentClassification(DocumentCategory.from(it.category), it.confidence, it.modelVersion, it.source == "user")
    },
    deleted = deletedAt != null,
    canEdit = canEdit,
    canDelete = canDelete,
)
