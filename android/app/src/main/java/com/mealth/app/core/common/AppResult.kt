package com.mealth.app.core.common

/**
 * Outcome of an operation that can fail in an expected way (network, server, not found…).
 * Repositories return [AppResult] instead of throwing so ViewModels handle every failure
 * explicitly. Programming errors still throw.
 */
sealed interface AppResult<out T> {
    data class Success<out T>(val value: T) : AppResult<T>
    data class Failure(val error: AppError) : AppResult<Nothing>
}

inline fun <T, R> AppResult<T>.map(transform: (T) -> R): AppResult<R> = when (this) {
    is AppResult.Success -> AppResult.Success(transform(value))
    is AppResult.Failure -> this
}

/** Expected failure categories, independent of the transport that produced them. */
sealed interface AppError {
    /** No connectivity, DNS failure, connection refused or reset. */
    data object Network : AppError

    /** The server did not answer in time. */
    data object Timeout : AppError

    /** The session is missing or expired. */
    data object Unauthorized : AppError

    data object NotFound : AppError

    /**
     * The server returned an error. [code] is the API's machine-readable error code,
     * [message] its plain-language explanation and [retryAfterSeconds] the wait the server
     * asked for when rate limiting.
     */
    data class Server(
        val httpStatus: Int,
        val code: String?,
        val message: String? = null,
        val retryAfterSeconds: Int? = null,
        val detail: String? = null,
    ) : AppError

    /** Anything else, e.g. a response the app could not parse. */
    data object Unknown : AppError
}
