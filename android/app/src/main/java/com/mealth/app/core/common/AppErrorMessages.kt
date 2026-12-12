package com.mealth.app.core.common

import androidx.annotation.StringRes
import com.mealth.app.R

/** User-facing, non-technical message for an [AppError]. */
@StringRes
fun AppError.messageRes(): Int = when (this) {
    AppError.Network -> R.string.error_network
    AppError.Timeout -> R.string.error_timeout
    AppError.Unauthorized -> R.string.error_unauthorized
    AppError.NotFound -> R.string.error_not_found
    is AppError.Server -> R.string.error_server
    AppError.Unknown -> R.string.error_unknown
}
