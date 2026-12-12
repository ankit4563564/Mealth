package com.mealth.app.feature.account

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.UiText
import com.mealth.app.core.common.toUiText
import com.mealth.app.core.designsystem.component.MealthPrimaryButton
import com.mealth.app.core.designsystem.component.MealthSecondaryButton
import com.mealth.app.core.designsystem.component.StatusLine
import com.mealth.app.core.designsystem.component.StatusTone
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.domain.model.DeviceSession
import com.mealth.app.domain.model.UserProfile
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable

@Serializable
data object AccountRoute

fun NavGraphBuilder.accountScreen(onBack: () -> Unit) {
    composable<AccountRoute> {
        val viewModel: AccountViewModel = hiltViewModel()
        val uiState by viewModel.uiState.collectAsStateWithLifecycle()
        AccountScreen(
            uiState = uiState,
            onBack = onBack,
            onRevokeDevice = viewModel::revokeDevice,
            onRevokeOthers = viewModel::revokeOthers,
            onCreateRecoveryCodes = viewModel::createRecoveryCodes,
            onSignOut = viewModel::signOut,
        )
    }
}

data class AccountUiState(
    val profile: UserProfile? = null,
    val devices: List<DeviceSession> = emptyList(),
    val recoveryCodes: List<String> = emptyList(),
    val isWorking: Boolean = false,
    val message: UiText? = null,
    val error: UiText? = null,
)

@HiltViewModel
class AccountViewModel @Inject constructor(private val auth: AuthRepository) : ViewModel() {
    private val mutableState = MutableStateFlow(AccountUiState())
    val uiState: StateFlow<AccountUiState> = mutableState.asStateFlow()

    init {
        load()
    }

    private fun load() {
        viewModelScope.launch {
            val profile = auth.me()
            val devices = auth.devices()
            mutableState.update {
                it.copy(
                    profile = (profile as? AppResult.Success)?.value,
                    devices = (devices as? AppResult.Success)?.value.orEmpty(),
                    error = (devices as? AppResult.Failure)?.error?.toUiText(),
                )
            }
        }
    }

    fun revokeDevice(device: DeviceSession) = work {
        when (val result = auth.revokeDevice(device.id)) {
            is AppResult.Success -> load()
            is AppResult.Failure -> mutableState.update { it.copy(error = result.error.toUiText()) }
        }
    }

    fun revokeOthers() = work {
        when (val result = auth.revokeOtherDevices()) {
            is AppResult.Success -> {
                mutableState.update {
                    it.copy(message = UiText.Plural(R.plurals.account_signed_out_others, result.value))
                }
                load()
            }
            is AppResult.Failure -> mutableState.update { it.copy(error = result.error.toUiText()) }
        }
    }

    fun createRecoveryCodes() = work {
        when (val result = auth.generateRecoveryCodes()) {
            is AppResult.Success -> mutableState.update { it.copy(recoveryCodes = result.value) }
            is AppResult.Failure -> mutableState.update { it.copy(error = result.error.toUiText()) }
        }
    }

    /** Session state changes to signed-out and the app returns to the sign-in screen. */
    fun signOut() = work { auth.signOut() }

    private fun work(block: suspend () -> Unit) {
        if (mutableState.value.isWorking) return
        mutableState.update { it.copy(isWorking = true, message = null, error = null) }
        viewModelScope.launch {
            block()
            mutableState.update { it.copy(isWorking = false) }
        }
    }
}

@Composable
fun AccountScreen(
    uiState: AccountUiState,
    onBack: () -> Unit,
    onRevokeDevice: (DeviceSession) -> Unit,
    onRevokeOthers: () -> Unit,
    onCreateRecoveryCodes: () -> Unit,
    onSignOut: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.lg),
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = MealthTheme.spacing.screenGutter, vertical = MealthTheme.spacing.md)
            .widthIn(max = MealthTheme.sizing.readingWidth),
    ) {
        TextButton(onClick = onBack) { Text(stringResource(R.string.back)) }
        Text(
            stringResource(R.string.account_title),
            style = MaterialTheme.typography.headlineLarge,
            modifier = Modifier.semantics {
                heading()
            },
        )
        uiState.profile?.let { profile ->
            Column {
                profile.displayName?.let { Text(it, style = MaterialTheme.typography.titleLarge) }
                profile.identities.forEach {
                    Text(
                        stringResource(R.string.account_signed_in_as, it),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        uiState.error?.let { StatusLine(it.resolve(), StatusTone.Attention) }
        uiState.message?.let { StatusLine(it.resolve(), StatusTone.Positive) }

        Text(stringResource(R.string.account_devices), style = MaterialTheme.typography.titleLarge)
        Surface(
            shape = MaterialTheme.shapes.large,
            color = MaterialTheme.colorScheme.surfaceContainer,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm),
                modifier = Modifier.padding(MealthTheme.spacing.lg),
            ) {
                uiState.devices.forEach { device ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(device.name, style = MaterialTheme.typography.bodyLarge)
                            Text(
                                if (device.current) {
                                    stringResource(R.string.account_this_device)
                                } else {
                                    stringResource(R.string.account_last_active, device.lastActiveAt.take(10))
                                },
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        if (!device.current) {
                            TextButton(onClick = { onRevokeDevice(device) }, enabled = !uiState.isWorking) {
                                Text(stringResource(R.string.account_sign_out_device))
                            }
                        }
                    }
                }
                if (uiState.devices.count { !it.current } > 0) {
                    MealthSecondaryButton(
                        stringResource(R.string.account_sign_out_others),
                        onClick = onRevokeOthers,
                        enabled = !uiState.isWorking,
                    )
                }
            }
        }

        Text(stringResource(R.string.account_recovery), style = MaterialTheme.typography.titleLarge)
        Text(
            stringResource(R.string.account_recovery_body),
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (uiState.recoveryCodes.isNotEmpty()) {
            Surface(
                shape = MaterialTheme.shapes.large,
                color = MaterialTheme.colorScheme.secondaryContainer,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    Modifier.padding(MealthTheme.spacing.lg),
                    verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs),
                ) {
                    StatusLine(stringResource(R.string.account_recovery_codes_note), StatusTone.Attention)
                    uiState.recoveryCodes.forEach {
                        Text(
                            it,
                            style = MaterialTheme.typography.titleMedium,
                            fontFamily = FontFamily.Monospace,
                            modifier = Modifier.testTag("recovery-code"),
                        )
                    }
                }
            }
        } else {
            MealthSecondaryButton(
                stringResource(R.string.account_recovery_create),
                onClick = onCreateRecoveryCodes,
                enabled = !uiState.isWorking,
            )
        }

        MealthPrimaryButton(
            text = stringResource(R.string.account_sign_out),
            onClick = onSignOut,
            enabled = !uiState.isWorking,
            modifier = Modifier.fillMaxWidth().testTag("sign-out"),
        )
        Text(
            stringResource(R.string.account_sign_out_note),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
