package com.mealth.app.data.vault

import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.database.PendingUploadEntity
import com.mealth.app.core.network.apiCall
import com.mealth.app.data.remote.MealthApi
import com.mealth.app.data.remote.dto.UploadCompleteDto
import com.mealth.app.data.remote.dto.UploadCreateDto
import com.mealth.app.data.remote.dto.UploadSessionDto
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import okio.source

/** How an upload attempt ended. */
sealed interface UploadOutcome {
    data class Done(val documentId: String) : UploadOutcome

    /** The same file is already in this family's vault. */
    data class Duplicate(val existingDocumentId: String?) : UploadOutcome

    /** The server will never accept this upload as it is (size, type, damaged file…). */
    data class Rejected(val code: String?, val message: String?) : UploadOutcome

    /** A temporary problem (connectivity, server busy): try again later. */
    data class Retry(val error: AppError) : UploadOutcome
}

/**
 * Uploads one staged file: registers it with the API (idempotently, keyed by the upload's
 * own id), sends the bytes straight to object storage through the signed URLs it gets back,
 * then asks the API to complete it. Running it again after any interruption resumes: the
 * API returns the same upload with the parts already stored, and only the rest are sent.
 *
 * [storage] must not add credentials or log URLs: signed URLs are short-lived secrets.
 */
class UploadEngine(private val api: MealthApi, private val storage: OkHttpClient, private val json: Json) {

    suspend fun run(
        upload: PendingUploadEntity,
        file: File,
        onRegistered: suspend (documentId: String) -> Unit,
        onProgress: suspend (uploadedBytes: Long) -> Unit,
    ): UploadOutcome {
        if (!file.exists() || file.length() != upload.sizeBytes) {
            return UploadOutcome.Rejected("staged_file_missing", null)
        }
        val session = when (val started = apiCall(json) { api.startUpload(upload.familyId, upload.toCreateDto()) }) {
            is AppResult.Failure -> return started.error.toOutcome()
            is AppResult.Success -> started.value
        }
        onRegistered(session.documentId)
        if (session.status != "uploading") return UploadOutcome.Done(session.documentId)

        try {
            sendBytes(session, upload, file, onProgress)
        } catch (exception: CancellationException) {
            throw exception
        } catch (exception: SignedUrlRejected) {
            // Expired or refused URL: registering again returns fresh ones.
            return UploadOutcome.Retry(AppError.Server(exception.status, "signed_url_rejected"))
        } catch (exception: IOException) {
            return UploadOutcome.Retry(AppError.Network)
        }

        return when (
            val done = apiCall(json) {
                api.completeUpload(upload.familyId, session.documentId, UploadCompleteDto())
            }
        ) {
            is AppResult.Success -> UploadOutcome.Done(done.value.id)
            is AppResult.Failure -> done.error.toOutcome()
        }
    }

    private suspend fun sendBytes(
        session: UploadSessionDto,
        upload: PendingUploadEntity,
        file: File,
        onProgress: suspend (Long) -> Unit,
    ) = withContext(Dispatchers.IO) {
        if (session.method == "single") {
            val url = requireNotNull(session.url) { "single upload without url" }
            put(url, file, 0, file.length(), upload.contentType, session.headers)
            onProgress(file.length())
            return@withContext
        }
        val partSize = requireNotNull(session.partSize) { "multipart upload without part size" }
        val done = session.uploadedParts.toSet()
        var sent = done.sumOf { partLength(it, partSize, file.length()) }
        onProgress(sent)
        for (part in session.parts.sortedBy { it.number }) {
            if (part.number in done) continue
            val offset = (part.number - 1) * partSize
            val length = partLength(part.number, partSize, file.length())
            put(part.url, file, offset, length, null, emptyMap())
            sent += length
            onProgress(sent)
        }
    }

    private fun put(
        url: String,
        file: File,
        offset: Long,
        length: Long,
        contentType: String?,
        headers: Map<String, String>,
    ) {
        val body = FileRangeBody(file, offset, length, contentType)
        val request = Request.Builder().url(url).put(body).apply {
            headers.forEach { (name, value) -> header(name, value) }
        }.build()
        storage.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw SignedUrlRejected(response.code)
        }
    }

    private fun AppError.toOutcome(): UploadOutcome = when (this) {
        AppError.Network, AppError.Timeout, AppError.Unauthorized -> UploadOutcome.Retry(this)
        AppError.NotFound -> UploadOutcome.Rejected("not_found", null)
        AppError.Unknown -> UploadOutcome.Retry(this)
        is AppError.Server -> when {
            code == "duplicate_document" -> UploadOutcome.Duplicate(detail)
            httpStatus == 429 || httpStatus >= 500 -> UploadOutcome.Retry(this)
            // e.g. upload_incomplete: send the missing parts on the next attempt.
            code == "upload_incomplete" -> UploadOutcome.Retry(this)
            else -> UploadOutcome.Rejected(code, message)
        }
    }

    private class SignedUrlRejected(val status: Int) : IOException("storage refused the upload: $status")

    companion object {
        fun partLength(number: Int, partSize: Long, total: Long): Long =
            minOf(partSize, total - (number - 1) * partSize).coerceAtLeast(0)
    }
}

internal fun PendingUploadEntity.toCreateDto() = UploadCreateDto(
    memberId = memberId,
    filename = displayName,
    contentType = contentType,
    sizeBytes = sizeBytes,
    sha256 = sha256,
    idempotencyKey = "android-$id",
    title = title,
    category = category,
    allowDuplicate = allowDuplicate,
)

/** Streams [length] bytes of [file] from [offset] without loading them into memory. */
private class FileRangeBody(
    private val file: File,
    private val offset: Long,
    private val length: Long,
    contentType: String?,
) : RequestBody() {
    private val mediaType = contentType?.toMediaType()

    override fun contentType() = mediaType

    override fun contentLength() = length

    override fun writeTo(sink: BufferedSink) {
        RandomAccessFile(file, "r").use { raf ->
            raf.seek(offset)
            java.nio.channels.Channels.newInputStream(raf.channel).source().use { source ->
                var remaining = length
                val buffer = okio.Buffer()
                while (remaining > 0) {
                    val read = source.read(buffer, minOf(remaining, SEGMENT))
                    if (read == -1L) throw IOException("staged file ended early")
                    sink.write(buffer, read)
                    remaining -= read
                }
            }
        }
    }

    private companion object {
        const val SEGMENT = 64L * 1024
    }
}
