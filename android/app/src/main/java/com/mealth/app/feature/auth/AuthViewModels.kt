package com.mealth.app.feature.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.R
import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.UiText
import com.mealth.app.core.common.toUiText
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.domain.model.OtpChallenge
import dagger.assisted.Assisted
import dagger.assisted.AssistedFactory
import dagger.assisted.AssistedInject
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// --- sign in -------------------------------------------------------------------------

data class SignInUiState(
    val identifier: String = "",
    val showValidation: Boolean = false,
    val isSending: Boolean = false,
    val error: UiText? = null,
    /** Set when a code was sent; the screen navigates and calls [SignInViewModel.onNavigated]. */
    val sentChallenge: OtpChallenge? = null,
) {
    val isValid: Boolean get() = IdentifierInput.isPlausible(identifier)
}

@HiltViewModel
class SignInViewModel @Inject constructor(private val auth: AuthRepository) : ViewModel() {
    private val mutableState = MutableStateFlow(SignInUiState())
    val uiState: StateFlow<SignInUiState> = mutableState.asStateFlow()

    fun onIdentifierChange(value: String) {
        mutableState.update { it.copy(identifier = value.take(MAX_LENGTH), error = null) }
    }

    fun onSubmit() {
        val state = mutableState.value
        if (state.isSending) return
        if (!state.isValid) {
            mutableState.update { it.copy(showValidation = true) }
            return
        }
        mutableState.update { it.copy(isSending = true, error = null) }
        viewModelScope.launch {
            when (val result = auth.requestCode(state.identifier)) {
                is AppResult.Success -> mutableState.update { it.copy(isSending = false, sentChallenge = result.value) }
                is AppResult.Failure -> mutableState.update {
                    it.copy(isSending = false, error = result.error.toUiText())
                }
            }
        }
    }

    fun onNavigated() {
        mutableState.update { it.copy(sentChallenge = null) }
    }

    private companion object {
        const val MAX_LENGTH = 254
    }
}

// --- code entry ----------------------------------------------------------------------

data class VerifyArgs(
    val identifier: String,
    val challengeId: String,
    val destination: String,
    val resendAvailableInSeconds: Int,
)

data class VerifyUiState(
    val destination: String,
    val code: String = "",
    val isVerifying: Boolean = false,
    val isResending: Boolean = false,
    val resendInSeconds: Int = 0,
    val error: UiText? = null,
    val notice: UiText? = null,
    /** The challenge can no longer succeed; only "send a new code" helps. */
    val challengeSpent: Boolean = false,
    val signedIn: Boolean = false,
    val needsProfile: Boolean = false,
) {
    val canVerify: Boolean get() = code.length == CODE_LENGTH && !isVerifying && !challengeSpent
    val canResend: Boolean get() = resendInSeconds == 0 && !isResending

    companion object {
        const val CODE_LENGTH = 6
    }
}

@HiltViewModel(assistedFactory = VerifyViewModel.Factory::class)
class VerifyViewModel @AssistedInject constructor(@Assisted args: VerifyArgs, private val auth: AuthRepository) :
    ViewModel() {

    @AssistedFactory
    interface Factory {
        fun create(args: VerifyArgs): VerifyViewModel
    }

    private val identifier = args.identifier
    private var challengeId = args.challengeId
    private var countdown: Job? = null

    private val mutableState = MutableStateFlow(VerifyUiState(destination = args.destination))
    val uiState: StateFlow<VerifyUiState> = mutableState.asStateFlow()

    init {
        startCountdown(args.resendAvailableInSeconds)
    }

    fun onCodeChange(value: String) {
        val digits = value.filter(Char::isDigit).take(VerifyUiState.CODE_LENGTH)
        mutableState.update { it.copy(code = digits, error = null) }
        if (digits.length == VerifyUiState.CODE_LENGTH) onVerify()
    }

    fun onVerify() {
        if (!mutableState.value.canVerify) return
        val code = mutableState.value.code
        mutableState.update { it.copy(isVerifying = true, error = null, notice = null) }
        viewModelScope.launch {
            when (val result = auth.verifyCode(challengeId, code)) {
                is AppResult.Success -> mutableState.update {
                    it.copy(isVerifying = false, signedIn = true, needsProfile = result.value.needsProfile)
                }
                is AppResult.Failure -> {
                    val spent = (result.error as? AppError.Server)?.code in SPENT_CODES
                    mutableState.update {
                        it.copy(isVerifying = false, code = "", error = result.error.toUiText(), challengeSpent = spent)
                    }
                }
            }
        }
    }

    fun onResend() {
        if (!mutableState.value.canResend) return
        mutableState.update { it.copy(isResending = true, error = null, notice = null) }
        viewModelScope.launch {
            when (val result = auth.requestCode(identifier)) {
                is AppResult.Success -> {
                    challengeId = result.value.challengeId
                    mutableState.update {
                        it.copy(
                            isResending = false,
                            code = "",
                            challengeSpent = false,
                            notice = UiText.Res(R.string.otp_resent),
                        )
                    }
                    startCountdown(result.value.resendAvailableInSeconds)
                }
                is AppResult.Failure -> {
                    mutableState.update { it.copy(isResending = false, error = result.error.toUiText()) }
                    (result.error as? AppError.Server)?.retryAfterSeconds?.let(::startCountdown)
                }
            }
        }
    }

    private fun startCountdown(seconds: Int) {
        countdown?.cancel()
        mutableState.update { it.copy(resendInSeconds = seconds.coerceAtLeast(0)) }
        countdown = viewModelScope.launch {
            while (mutableState.value.resendInSeconds > 0) {
                delay(TICK_MILLIS)
                mutableState.update { it.copy(resendInSeconds = (it.resendInSeconds - 1).coerceAtLeast(0)) }
            }
        }
    }

    private companion object {
        const val TICK_MILLIS = 1_000L
        val SPENT_CODES = setOf("otp_expired", "otp_attempts_exceeded", "rate_limited")
    }
}

// --- profile -------------------------------------------------------------------------

data class ProfileUiState(
    val name: String = "",
    val isSaving: Boolean = false,
    val error: UiText? = null,
    val done: Boolean = false,
) {
    val canSave: Boolean get() = name.trim().length in 1..MAX_NAME && !isSaving

    companion object {
        const val MAX_NAME = 80
    }
}

@HiltViewModel
class ProfileViewModel @Inject constructor(private val auth: AuthRepository) : ViewModel() {
    private val mutableState = MutableStateFlow(ProfileUiState())
    val uiState: StateFlow<ProfileUiState> = mutableState.asStateFlow()

    fun onNameChange(value: String) = mutableState.update {
        it.copy(name = value.take(ProfileUiState.MAX_NAME), error = null)
    }

    fun onSave() {
        if (!mutableState.value.canSave) return
        mutableState.update { it.copy(isSaving = true, error = null) }
        viewModelScope.launch {
            when (val result = auth.saveDisplayName(mutableState.value.name)) {
                is AppResult.Success -> mutableState.update { it.copy(isSaving = false, done = true) }
                is AppResult.Failure -> mutableState.update {
                    it.copy(isSaving = false, error = result.error.toUiText())
                }
            }
        }
    }
}

// --- recovery ------------------------------------------------------------------------

data class RecoveryUiState(
    val identifier: String = "",
    val code: String = "",
    val isSubmitting: Boolean = false,
    val error: UiText? = null,
    val signedIn: Boolean = false,
    val needsProfile: Boolean = false,
) {
    val canSubmit: Boolean
        get() = IdentifierInput.isPlausible(identifier) &&
            code.count(Char::isLetterOrDigit) == CODE_CHARS &&
            !isSubmitting

    companion object {
        const val CODE_CHARS = 12
    }
}

@HiltViewModel
class RecoveryViewModel @Inject constructor(private val auth: AuthRepository) : ViewModel() {
    private val mutableState = MutableStateFlow(RecoveryUiState())
    val uiState: StateFlow<RecoveryUiState> = mutableState.asStateFlow()

    fun onIdentifierChange(value: String) = mutableState.update { it.copy(identifier = value.take(254), error = null) }

    fun onCodeChange(value: String) = mutableState.update { it.copy(code = value.uppercase().take(20), error = null) }

    fun onSubmit() {
        val state = mutableState.value
        if (!state.canSubmit) return
        mutableState.update { it.copy(isSubmitting = true, error = null) }
        viewModelScope.launch {
            when (val result = auth.recover(state.identifier, state.code)) {
                is AppResult.Success -> mutableState.update {
                    it.copy(isSubmitting = false, signedIn = true, needsProfile = result.value.needsProfile)
                }
                is AppResult.Failure -> mutableState.update {
                    it.copy(isSubmitting = false, error = result.error.toUiText())
                }
            }
        }
    }
}
