package com.mealth.app.core.network

import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import java.io.IOException
import java.io.InterruptedIOException
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import retrofit2.HttpException

/**
 * Runs a Retrofit call and converts every expected failure into an [AppResult.Failure].
 * Coroutine cancellation is always propagated.
 */
suspend fun <T> apiCall(json: Json, block: suspend () -> T): AppResult<T> = try {
    AppResult.Success(block())
} catch (exception: CancellationException) {
    throw exception
} catch (exception: HttpException) {
    AppResult.Failure(exception.toAppError(json))
} catch (exception: InterruptedIOException) {
    // SocketTimeoutException is a subclass.
    AppResult.Failure(AppError.Timeout)
} catch (exception: IOException) {
    AppResult.Failure(AppError.Network)
} catch (exception: SerializationException) {
    AppResult.Failure(AppError.Unknown)
} catch (exception: IllegalArgumentException) {
    // Retrofit/kotlinx.serialization report malformed payloads this way too.
    AppResult.Failure(AppError.Unknown)
}

internal fun HttpException.toAppError(json: Json): AppError {
    val status = code()
    return when (status) {
        401 -> AppError.Unauthorized
        404 -> AppError.NotFound
        else -> {
            val error = errorBody(json)
            AppError.Server(
                httpStatus = status,
                code = error?.code,
                message = error?.message,
                retryAfterSeconds = response()?.headers()?.get("Retry-After")?.toIntOrNull(),
                detail = error?.details?.firstOrNull()?.message,
            )
        }
    }
}

private fun HttpException.errorBody(json: Json): ApiErrorBody? {
    val body = response()?.errorBody()?.string().orEmpty()
    if (body.isBlank()) return null
    return try {
        json.decodeFromString(ApiErrorEnvelope.serializer(), body).error
    } catch (ignored: SerializationException) {
        null
    } catch (ignored: IllegalArgumentException) {
        null
    }
}
