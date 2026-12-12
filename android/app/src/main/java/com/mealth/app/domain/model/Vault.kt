package com.mealth.app.domain.model

/** Document categories, mirroring the server's list (backend/app/modules/vault/models.py). */
enum class DocumentCategory(val wire: String) {
    PRESCRIPTION("prescription"),
    LAB_REPORT("lab_report"),
    IMAGING_REPORT("imaging_report"),
    CONSULTATION_NOTE("consultation_note"),
    DISCHARGE_SUMMARY("discharge_summary"),
    VACCINATION_RECORD("vaccination_record"),
    INVESTIGATION_ORDER("investigation_order"),
    REFERRAL("referral"),
    MEDICAL_BILL("medical_bill"),
    OTHER("other"),
    ;

    companion object {
        fun from(wire: String?): DocumentCategory? = entries.firstOrNull { it.wire == wire }
    }
}

/**
 * What the user sees about a document's progress. The server's status and processing stage
 * are combined into one progressive state.
 */
enum class DocumentState {
    UPLOADING,
    UPLOADED,
    READING,
    CLASSIFYING,
    EXTRACTING,
    PARTIALLY_PROCESSED,
    SEARCHABLE,
    AWAITING_VERIFICATION,
    VERIFIED,
    FAILED,
    ;

    val isWorking: Boolean get() = this in setOf(UPLOADED, READING, CLASSIFYING, EXTRACTING)

    companion object {
        fun from(status: String, stage: String?, searchable: Boolean): DocumentState = when (status) {
            "uploading" -> UPLOADING
            "failed", "cancelled" -> FAILED
            "verified" -> VERIFIED
            "awaiting_review" -> AWAITING_VERIFICATION
            "partial" -> PARTIALLY_PROCESSED
            "uploaded", "processing" -> when (stage) {
                "reading" -> READING
                "classifying" -> CLASSIFYING
                "extracting" -> EXTRACTING
                "indexing", "done" -> if (searchable) SEARCHABLE else EXTRACTING
                else -> UPLOADED
            }
            else -> if (searchable) SEARCHABLE else UPLOADED
        }
    }
}

data class VaultDocument(
    val id: String,
    val memberId: String,
    val title: String,
    val category: DocumentCategory?,
    val categoryConfirmedByUser: Boolean,
    val documentDate: String?,
    val state: DocumentState,
    val contentType: String,
    val sizeBytes: Long,
    val pageCount: Int?,
    val tags: List<String>,
    val needsReview: Int,
    val createdAt: String,
    val version: Int,
) {
    val isPdf: Boolean get() = contentType == "application/pdf"
}

data class DocumentClassification(
    val category: DocumentCategory?,
    val confidence: Double?,
    val modelVersion: String,
    val byUser: Boolean,
)

data class VaultDocumentDetail(
    val document: VaultDocument,
    val originalFilename: String,
    val failureMessage: String?,
    val classification: DocumentClassification?,
    val deleted: Boolean,
    val canEdit: Boolean,
    val canDelete: Boolean,
)

data class VaultOverview(
    val total: Int,
    val byCategory: Map<String, Int>,
    val needsAttention: Int,
    val processing: Int,
    val failed: Int,
    val recent: List<VaultDocument>,
    val attention: List<VaultDocument>,
)

enum class DocumentSort(val wire: String) {
    NEWEST("newest"),
    OLDEST("oldest"),
    DOCUMENT_DATE("document_date"),
    TITLE("title"),
}

data class DocumentQuery(
    val memberId: String? = null,
    val category: DocumentCategory? = null,
    val tag: String? = null,
    val text: String = "",
    val needsAttention: Boolean = false,
    val sort: DocumentSort = DocumentSort.NEWEST,
) {
    val isFiltered: Boolean
        get() = category != null || tag != null || text.isNotBlank() || needsAttention
}

data class DocumentPage(val documents: List<VaultDocument>, val nextCursor: String?)

data class DocumentVersion(
    val number: Int,
    val filename: String,
    val sizeBytes: Long,
    val status: String,
    val at: String,
)

data class DocumentEvent(val event: String, val at: String)

data class DocumentHistory(val versions: List<DocumentVersion>, val events: List<DocumentEvent>)

data class DocumentLink(val url: String, val contentType: String, val filename: String)

/** Metadata the user can change. Null means "leave as is". */
data class DocumentEdit(
    val title: String? = null,
    val category: DocumentCategory? = null,
    val documentDate: String? = null,
    val clearDocumentDate: Boolean = false,
    val memberId: String? = null,
)

object VaultPermissions {
    const val READ = "records.read"
    const val UPLOAD = "records.upload"
    const val EDIT = "records.edit"
    const val DELETE = "records.delete"
}
