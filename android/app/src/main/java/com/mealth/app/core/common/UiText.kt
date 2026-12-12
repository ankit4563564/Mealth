package com.mealth.app.core.common

import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import androidx.compose.runtime.Composable
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.mealth.app.R

/** Text for the UI that ViewModels can produce without a Context. */
sealed interface UiText {
    data class Res(@StringRes val id: Int, val args: List<Any> = emptyList()) : UiText

    /** A quantity string; [count] picks the form and is also the first format argument. */
    data class Plural(@PluralsRes val id: Int, val count: Int) : UiText

    /** A plain-language message written by the server for end users. */
    data class Server(val text: String) : UiText

    @Composable
    fun resolve(): String = when (this) {
        is Res -> stringResource(id, *args.toTypedArray())
        is Plural -> pluralStringResource(id, count, count)
        is Server -> text
    }
}

/**
 * Maps an [AppError] to something a person can act on. Server messages are used for
 * client errors because the API writes them for end users; technical details never are.
 */
fun AppError.toUiText(): UiText = when (this) {
    is AppError.Server -> when {
        httpStatus == 429 && retryAfterSeconds != null && retryAfterSeconds <= 600 ->
            UiText.Plural(R.plurals.auth_rate_limited, retryAfterSeconds)
        httpStatus == 429 -> UiText.Res(R.string.auth_rate_limited_later)
        code == "otp_invalid" && detail != null -> UiText.Res(R.string.otp_wrong, listOf(detail))
        code == "otp_expired" -> UiText.Res(R.string.otp_expired)
        code == "otp_attempts_exceeded" -> UiText.Res(R.string.otp_burned)
        code == "invalid_recovery" -> UiText.Res(R.string.recovery_invalid)
        code == "reauthentication_required" -> UiText.Res(R.string.account_recovery_reauth)
        httpStatus in 400..499 && !message.isNullOrBlank() -> UiText.Server(message)
        else -> UiText.Res(messageRes())
    }
    else -> UiText.Res(messageRes())
}
