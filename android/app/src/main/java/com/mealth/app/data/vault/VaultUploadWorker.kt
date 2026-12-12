package com.mealth.app.data.vault

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.mealth.app.core.common.AppError
import com.mealth.app.core.database.LocalDatabase
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import java.io.File

/**
 * Runs one upload in the background, with progress, retries (exponential backoff, only for
 * temporary problems) and resumption. Its input is only the upload's id: everything else is
 * read from the encrypted database, so WorkManager's own (unencrypted) store never holds a
 * file name or any medical detail.
 */
@HiltWorker
class VaultUploadWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted params: WorkerParameters,
    private val database: LocalDatabase,
    private val engine: UploadEngine,
    private val uploads: UploadManager,
) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val id = inputData.getString(KEY_UPLOAD_ID) ?: return Result.failure()
        val dao = database.get().pendingUploadDao()
        val upload = dao.get(id) ?: return Result.success() // cancelled meanwhile
        dao.progress(id, UploadManager.UPLOADING, upload.uploadedBytes)

        val outcome = engine.run(
            upload = upload,
            file = File(upload.stagedPath),
            onRegistered = { documentId -> dao.registered(id, documentId) },
            onProgress = { bytes -> dao.progress(id, UploadManager.UPLOADING, bytes) },
        )
        return when (outcome) {
            is UploadOutcome.Done -> {
                uploads.forget(upload)
                Result.success()
            }
            is UploadOutcome.Duplicate -> {
                dao.failed(id, UploadManager.DUPLICATE, "duplicate_document", null, outcome.existingDocumentId)
                Result.success()
            }
            is UploadOutcome.Rejected -> {
                dao.failed(id, UploadManager.FAILED, outcome.code, outcome.message, null)
                Result.success()
            }
            is UploadOutcome.Retry -> if (runAttemptCount + 1 >= MAX_ATTEMPTS) {
                dao.failed(id, UploadManager.FAILED, outcome.error.code(), null, null)
                Result.success()
            } else {
                dao.progress(id, UploadManager.QUEUED, dao.get(id)?.uploadedBytes ?: 0)
                Result.retry()
            }
        }
    }

    private fun AppError.code(): String = when (this) {
        AppError.Network, AppError.Timeout -> "network"
        AppError.Unauthorized -> "signed_out"
        is AppError.Server -> code ?: "server"
        else -> "unknown"
    }

    companion object {
        const val KEY_UPLOAD_ID = "upload_id"
        const val MAX_ATTEMPTS = 6
    }
}
