package com.mealth.app.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

@Serializable
data class UploadCreateDto(
    @SerialName("member_id") val memberId: String,
    val filename: String,
    @SerialName("content_type") val contentType: String,
    @SerialName("size_bytes") val sizeBytes: Long,
    val sha256: String,
    @SerialName("idempotency_key") val idempotencyKey: String,
    val title: String? = null,
    val category: String? = null,
    @SerialName("document_date") val documentDate: String? = null,
    val tags: List<String> = emptyList(),
    @SerialName("allow_duplicate") val allowDuplicate: Boolean = false,
)

@Serializable
data class PartUrlDto(val number: Int, val url: String)

@Serializable
data class UploadSessionDto(
    @SerialName("document_id") val documentId: String,
    @SerialName("version_id") val versionId: String,
    val status: String,
    val method: String,
    val url: String? = null,
    val headers: Map<String, String> = emptyMap(),
    @SerialName("part_size") val partSize: Long? = null,
    @SerialName("part_count") val partCount: Int? = null,
    val parts: List<PartUrlDto> = emptyList(),
    @SerialName("uploaded_parts") val uploadedParts: List<Int> = emptyList(),
    @SerialName("expires_at") val expiresAt: String,
)

@Serializable
data class PartUrlsRequestDto(@SerialName("part_numbers") val partNumbers: List<Int>)

@Serializable
data class CompletedPartDto(val number: Int, val etag: String)

@Serializable
data class UploadCompleteDto(val parts: List<CompletedPartDto> = emptyList())

@Serializable
data class DocumentSummaryDto(
    val id: String,
    @SerialName("member_id") val memberId: String,
    val title: String,
    val category: String? = null,
    @SerialName("category_source") val categorySource: String? = null,
    @SerialName("document_date") val documentDate: String? = null,
    val status: String,
    @SerialName("processing_stage") val processingStage: String? = null,
    val searchable: Boolean = false,
    @SerialName("content_type") val contentType: String,
    @SerialName("size_bytes") val sizeBytes: Long,
    @SerialName("page_count") val pageCount: Int? = null,
    val tags: List<String> = emptyList(),
    @SerialName("needs_review") val needsReview: Int = 0,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
    val version: Int,
)

@Serializable
data class ClassificationDto(
    val category: String,
    val confidence: Double? = null,
    @SerialName("model_version") val modelVersion: String,
    val source: String,
    val reasons: List<JsonObject> = emptyList(),
)

@Serializable
data class DocumentDetailDto(
    val id: String,
    @SerialName("member_id") val memberId: String,
    val title: String,
    val category: String? = null,
    @SerialName("category_source") val categorySource: String? = null,
    @SerialName("document_date") val documentDate: String? = null,
    val status: String,
    @SerialName("processing_stage") val processingStage: String? = null,
    val searchable: Boolean = false,
    @SerialName("content_type") val contentType: String,
    @SerialName("size_bytes") val sizeBytes: Long,
    @SerialName("page_count") val pageCount: Int? = null,
    val tags: List<String> = emptyList(),
    @SerialName("needs_review") val needsReview: Int = 0,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
    val version: Int,
    @SerialName("original_filename") val originalFilename: String,
    @SerialName("failure_code") val failureCode: String? = null,
    @SerialName("failure_message") val failureMessage: String? = null,
    val classification: ClassificationDto? = null,
    @SerialName("deleted_at") val deletedAt: String? = null,
    @SerialName("can_edit") val canEdit: Boolean = false,
    @SerialName("can_delete") val canDelete: Boolean = false,
)

@Serializable
data class DocumentListDto(
    val items: List<DocumentSummaryDto>,
    @SerialName("next_cursor") val nextCursor: String? = null,
)

@Serializable
data class VaultOverviewDto(
    val total: Int,
    @SerialName("by_category") val byCategory: Map<String, Int> = emptyMap(),
    @SerialName("needs_attention") val needsAttention: Int = 0,
    val processing: Int = 0,
    val failed: Int = 0,
    val recent: List<DocumentSummaryDto> = emptyList(),
    val attention: List<DocumentSummaryDto> = emptyList(),
)

@Serializable
data class DocumentUpdateDto(
    val version: Int,
    val title: String? = null,
    val category: String? = null,
    @SerialName("document_date") val documentDate: String? = null,
    @SerialName("clear_document_date") val clearDocumentDate: Boolean = false,
    @SerialName("member_id") val memberId: String? = null,
)

@Serializable
data class TagsUpdateDto(val tags: List<String>)

@Serializable
data class SignedUrlDto(
    val url: String,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("content_type") val contentType: String,
    val filename: String,
)

@Serializable
data class PageDto(
    @SerialName("page_number") val pageNumber: Int,
    val width: Int,
    val height: Int,
    @SerialName("text_source") val textSource: String,
    @SerialName("mean_confidence") val meanConfidence: Double? = null,
    @SerialName("preview_url") val previewUrl: String? = null,
)

@Serializable
data class PagesDto(val pages: List<PageDto>, @SerialName("expires_at") val expiresAt: String)

@Serializable
data class HistoryEntryDto(val at: String, val event: String)

@Serializable
data class VersionDto(
    val id: String,
    @SerialName("version_number") val versionNumber: Int,
    @SerialName("original_filename") val originalFilename: String,
    @SerialName("content_type") val contentType: String,
    @SerialName("size_bytes") val sizeBytes: Long,
    @SerialName("upload_status") val uploadStatus: String,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class HistoryDto(val versions: List<VersionDto>, val events: List<HistoryEntryDto>)
