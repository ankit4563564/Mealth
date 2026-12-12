package com.mealth.app.data.vault

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.workDataOf
import com.mealth.app.core.database.LocalDatabase
import com.mealth.app.core.database.PendingUploadEntity
import com.mealth.app.core.network.apiCall
import com.mealth.app.data.remote.MealthApi
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.emitAll
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json

/** An upload the user can see in the vault while it is in progress or needs attention. */
data class PendingUpload(
    val id: String,
    val memberId: String,
    val displayName: String,
    val sizeBytes: Long,
    val uploadedBytes: Long,
    val state: State,
    val documentId: String?,
    val errorMessage: String?,
    val duplicateOf: String?,
) {
    enum class State { QUEUED, UPLOADING, FAILED, DUPLICATE }

    val progress: Float get() = if (sizeBytes == 0L) 0f else (uploadedBytes.toFloat() / sizeBytes).coerceIn(0f, 1f)
}

/** Why a picked file was not queued. */
data class SkippedFile(val name: String, val reason: SkipReason)

enum class SkipReason { UNSUPPORTED_TYPE, TOO_LARGE, EMPTY, UNREADABLE }

data class UploadRequest(val familyId: String, val memberId: String, val category: String? = null)

/**
 * Queues files for upload. Each picked file is copied into app-private storage (so the
 * upload survives the source app revoking access, and can resume), hashed with SHA-256 for
 * duplicate detection and integrity, recorded in the encrypted database and handed to
 * WorkManager, which only receives the upload's id.
 *
 * Staged copies live in app-private internal storage, which Android encrypts at rest with
 * file-based encryption; they are deleted as soon as the upload ends or is cancelled, and on
 * sign-out.
 */
class UploadManager(
    private val context: Context,
    private val database: LocalDatabase,
    private val api: MealthApi,
    private val json: Json,
    private val workManager: () -> WorkManager = { WorkManager.getInstance(context) },
) {
    private val dao get() = database.get().pendingUploadDao()
    private val stagingDir get() = File(context.filesDir, STAGING_DIR).apply { mkdirs() }

    fun observe(familyId: String): Flow<List<PendingUpload>> = flow {
        emitAll(dao.observe(familyId).map { list -> list.map { it.toPending() } })
    }

    /** Copies, validates and queues every file; returns the ones that were skipped. */
    suspend fun enqueue(request: UploadRequest, uris: List<Uri>): List<SkippedFile> = withContext(Dispatchers.IO) {
        val skipped = mutableListOf<SkippedFile>()
        for (uri in uris) {
            when (val staged = stage(uri)) {
                is Staged.Skipped -> skipped += staged.file
                is Staged.Ok -> {
                    val id = staged.id
                    dao.upsert(
                        PendingUploadEntity(
                            id = id,
                            familyId = request.familyId,
                            memberId = request.memberId,
                            displayName = staged.name,
                            contentType = staged.contentType,
                            sizeBytes = staged.size,
                            sha256 = staged.sha256,
                            stagedPath = staged.path,
                            title = null,
                            category = request.category,
                            allowDuplicate = false,
                            state = QUEUED,
                            documentId = null,
                            uploadedBytes = 0,
                            errorCode = null,
                            errorMessage = null,
                            duplicateOf = null,
                            createdAt = System.currentTimeMillis(),
                        ),
                    )
                    schedule(id)
                }
            }
        }
        skipped
    }

    suspend fun retry(id: String) {
        val upload = dao.get(id) ?: return
        dao.failed(id, QUEUED, null, null, null)
        dao.progress(id, QUEUED, upload.uploadedBytes)
        schedule(id)
    }

    /** The user confirmed they want a second copy of a file already in the vault. */
    suspend fun uploadAnyway(id: String) {
        val upload = dao.get(id) ?: return
        dao.upsert(upload.copy(allowDuplicate = true, state = QUEUED, errorCode = null, errorMessage = null))
        schedule(id)
    }

    /** Stops the upload, tells the server to discard what it has, and forgets the file. */
    suspend fun cancel(id: String) {
        workManager().cancelUniqueWork(workName(id))
        val upload = dao.get(id) ?: return
        upload.documentId?.let { documentId ->
            // Best effort: a server-side upload that is never completed is also cleaned up.
            apiCall(json) { api.cancelUpload(upload.familyId, documentId) }
        }
        forget(upload)
    }

    internal suspend fun forget(upload: PendingUploadEntity) {
        File(upload.stagedPath).delete()
        dao.delete(upload.id)
    }

    /** Sign-out: stop every upload and delete every staged file. */
    fun wipe() {
        workManager().cancelAllWorkByTag(WORK_TAG)
        File(context.filesDir, STAGING_DIR).deleteRecursively()
        File(context.filesDir, CAMERA_DIR).deleteRecursively()
    }

    /** A fresh file the camera app can write one photo into (see res/xml/vault_file_paths.xml). */
    fun newCameraFile(): File = File(File(context.filesDir, CAMERA_DIR).apply { mkdirs() }, "${UUID.randomUUID()}.jpg")

    private fun schedule(id: String) {
        val request = OneTimeWorkRequestBuilder<VaultUploadWorker>()
            .setInputData(workDataOf(VaultUploadWorker.KEY_UPLOAD_ID to id))
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, BACKOFF_SECONDS, TimeUnit.SECONDS)
            .addTag(WORK_TAG)
            .build()
        workManager().enqueueUniqueWork(workName(id), ExistingWorkPolicy.REPLACE, request)
    }

    private sealed interface Staged {
        data class Ok(
            val id: String,
            val name: String,
            val contentType: String,
            val size: Long,
            val sha256: String,
            val path: String,
        ) : Staged

        data class Skipped(val file: SkippedFile) : Staged
    }

    private fun stage(uri: Uri): Staged {
        val resolver = context.contentResolver
        val name = displayName(resolver, uri)
        val contentType = normaliseType(resolver.getType(uri), name)
            ?: return Staged.Skipped(SkippedFile(name, SkipReason.UNSUPPORTED_TYPE))
        val id = UUID.randomUUID().toString()
        val target = File(stagingDir, id)
        val digest = MessageDigest.getInstance("SHA-256")
        val size = try {
            val input = resolver.openInputStream(uri) ?: throw IOException("no stream")
            input.use { source ->
                target.outputStream().use { sink ->
                    val buffer = ByteArray(BUFFER)
                    var total = 0L
                    while (true) {
                        val read = source.read(buffer)
                        if (read < 0) break
                        total += read
                        if (total > MAX_BYTES) break
                        digest.update(buffer, 0, read)
                        sink.write(buffer, 0, read)
                    }
                    total
                }
            }
        } catch (exception: IOException) {
            target.delete()
            return Staged.Skipped(SkippedFile(name, SkipReason.UNREADABLE))
        } catch (exception: SecurityException) {
            target.delete()
            return Staged.Skipped(SkippedFile(name, SkipReason.UNREADABLE))
        }
        val reason = when {
            size > MAX_BYTES -> SkipReason.TOO_LARGE
            size == 0L -> SkipReason.EMPTY
            else -> null
        }
        if (reason != null) {
            target.delete()
            return Staged.Skipped(SkippedFile(name, reason))
        }
        if (uri.scheme == ContentResolver.SCHEME_CONTENT && uri.authority == "${context.packageName}.vaultfiles") {
            // A photo we took ourselves: the staged copy is now the only one needed.
            File(File(context.filesDir, CAMERA_DIR), uri.lastPathSegment.orEmpty()).delete()
        }
        return Staged.Ok(id, name, contentType, size, digest.digest().toHex(), target.path)
    }

    private fun displayName(resolver: ContentResolver, uri: Uri): String {
        val queried = runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) cursor.getString(0) else null
            }
        }.getOrNull()
        return queried?.takeIf { it.isNotBlank() } ?: uri.lastPathSegment ?: "document"
    }

    companion object {
        const val WORK_TAG = "vault-upload"
        const val STAGING_DIR = "vault-staging"
        const val CAMERA_DIR = "vault-camera"
        const val MAX_BYTES = 50L * 1024 * 1024
        const val QUEUED = "queued"
        const val UPLOADING = "uploading"
        const val FAILED = "failed"
        const val DUPLICATE = "duplicate"
        private const val BUFFER = 64 * 1024
        private const val BACKOFF_SECONDS = 15L

        fun workName(id: String) = "vault-upload-$id"

        private val TYPES = setOf("application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif")

        /** The server's accepted types; guesses from the extension when the provider gives none. */
        fun normaliseType(reported: String?, name: String): String? {
            val type = reported?.lowercase()?.substringBefore(';')?.trim()
            if (type in TYPES) return type
            if (type == "image/jpg") return "image/jpeg"
            return when (name.substringAfterLast('.', "").lowercase()) {
                "pdf" -> "application/pdf"
                "jpg", "jpeg" -> "image/jpeg"
                "png" -> "image/png"
                "heic" -> "image/heic"
                "heif" -> "image/heif"
                else -> null
            }
        }

        private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }
    }
}

internal fun PendingUploadEntity.toPending() = PendingUpload(
    id = id,
    memberId = memberId,
    displayName = displayName,
    sizeBytes = sizeBytes,
    uploadedBytes = uploadedBytes,
    state = when (state) {
        UploadManager.UPLOADING -> PendingUpload.State.UPLOADING
        UploadManager.FAILED -> PendingUpload.State.FAILED
        UploadManager.DUPLICATE -> PendingUpload.State.DUPLICATE
        else -> PendingUpload.State.QUEUED
    },
    documentId = documentId,
    errorMessage = errorMessage,
    duplicateOf = duplicateOf,
)
