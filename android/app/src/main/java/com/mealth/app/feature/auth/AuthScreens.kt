package com.mealth.app.feature.auth

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.mealth.app.R
import com.mealth.app.core.common.UiText
import com.mealth.app.core.designsystem.component.MealthPrimaryButton
import com.mealth.app.core.designsystem.component.StatusLine
import com.mealth.app.core.designsystem.component.StatusTone
import com.mealth.app.core.designsystem.theme.MealthTheme

/** Shared layout of the sign-in flow: an editorial heading block over a single task. */
@Composable
internal fun AuthLayout(
    eyebrow: String,
    title: String,
    body: String?,
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(color = MaterialTheme.colorScheme.background, modifier = modifier.fillMaxSize()) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier
                .safeDrawingPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = MealthTheme.spacing.screenGutter)
                .padding(top = MealthTheme.spacing.md, bottom = MealthTheme.spacing.xl)
                .widthIn(max = MealthTheme.sizing.readingWidth),
        ) {
            if (onBack != null) {
                TextButton(onClick = onBack, modifier = Modifier.padding(start = 0.dp)) {
                    Text(stringResource(R.string.back), style = MaterialTheme.typography.labelLarge)
                }
            } else {
                Spacer(Modifier.height(MealthTheme.spacing.xxl))
            }
            Spacer(Modifier.height(MealthTheme.spacing.lg))
            Text(text = eyebrow, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            Text(
                text = title,
                style = MaterialTheme.typography.headlineLarge,
                modifier = Modifier.semantics { heading() },
            )
            if (body != null) {
                Text(
                    text = body,
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Spacer(Modifier.height(MealthTheme.spacing.xs))
            content()
        }
    }
}

@Composable
internal fun FormMessage(text: UiText?, tone: StatusTone = StatusTone.Attention) {
    if (text == null) return
    StatusLine(
        text = text.resolve(),
        tone = tone,
        modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    )
}

internal fun progressLabel(isBusy: Boolean, label: String): String = if (isBusy) "$label…" else label

// --- sign in -------------------------------------------------------------------------

@Composable
fun SignInScreen(
    uiState: SignInUiState,
    banner: UiText?,
    onIdentifierChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onUseRecovery: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthLayout(
        eyebrow = stringResource(R.string.auth_eyebrow),
        title = stringResource(R.string.auth_title),
        body = stringResource(R.string.auth_body),
        modifier = modifier,
    ) {
        if (banner != null) FormMessage(banner, StatusTone.Pending)
        val invalid = uiState.showValidation && !uiState.isValid
        OutlinedTextField(
            value = uiState.identifier,
            onValueChange = onIdentifierChange,
            label = { Text(stringResource(R.string.auth_identifier_label)) },
            supportingText = {
                Text(stringResource(if (invalid) R.string.auth_identifier_invalid else R.string.auth_identifier_hint))
            },
            isError = invalid,
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { onSubmit() }),
            modifier = Modifier
                .fillMaxWidth()
                .testTag("identifier"),
        )
        FormMessage(uiState.error)
        MealthPrimaryButton(
            text = progressLabel(uiState.isSending, stringResource(R.string.auth_send_code)),
            onClick = onSubmit,
            enabled = !uiState.isSending,
            modifier = Modifier.fillMaxWidth(),
        )
        TextButton(onClick = onUseRecovery, modifier = Modifier.align(Alignment.CenterHorizontally)) {
            Text(stringResource(R.string.auth_use_recovery))
        }
    }
}

// --- code entry ----------------------------------------------------------------------

@Composable
fun VerifyScreen(
    uiState: VerifyUiState,
    onCodeChange: (String) -> Unit,
    onVerify: () -> Unit,
    onResend: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthLayout(
        eyebrow = stringResource(R.string.auth_eyebrow),
        title = stringResource(R.string.otp_title),
        body = stringResource(R.string.otp_body, uiState.destination),
        onBack = onBack,
        modifier = modifier,
    ) {
        CodeField(
            code = uiState.code,
            onCodeChange = onCodeChange,
            enabled = !uiState.isVerifying && !uiState.challengeSpent,
        )
        FormMessage(uiState.error)
        FormMessage(uiState.notice, StatusTone.Positive)
        MealthPrimaryButton(
            text = progressLabel(uiState.isVerifying, stringResource(R.string.otp_verify)),
            onClick = onVerify,
            enabled = uiState.canVerify,
            modifier = Modifier.fillMaxWidth(),
        )
        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
            if (uiState.canResend) {
                TextButton(onClick = onResend, modifier = Modifier.testTag("resend")) {
                    Text(stringResource(R.string.otp_resend))
                }
            } else if (uiState.isResending) {
                CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
            } else {
                Text(
                    text = stringResource(R.string.otp_resend_in, uiState.resendInSeconds),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier
                        .padding(vertical = MealthTheme.spacing.sm)
                        .testTag("resend-countdown"),
                )
            }
        }
        TextButton(onClick = onBack, modifier = Modifier.align(Alignment.CenterHorizontally)) {
            Text(stringResource(R.string.otp_change))
        }
    }
}

/**
 * Six digit cells over one hidden text field, so paste, autofill (SMS one-time codes) and
 * accessibility services see a single ordinary input.
 */
@Composable
private fun CodeField(code: String, onCodeChange: (String) -> Unit, enabled: Boolean) {
    val focusRequester = remember { FocusRequester() }
    val label = stringResource(R.string.otp_code_label)
    LaunchedEffect(Unit) { focusRequester.requestFocus() }
    BasicTextField(
        value = code,
        onValueChange = onCodeChange,
        enabled = enabled,
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = ImeAction.Done),
        modifier = Modifier
            .fillMaxWidth()
            .focusRequester(focusRequester)
            .testTag("otp")
            .semantics { contentDescription = label },
        decorationBox = {
            Row(
                horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs),
                modifier = Modifier.fillMaxWidth(),
            ) {
                repeat(VerifyUiState.CODE_LENGTH) { index ->
                    val char = code.getOrNull(index)
                    val active = index == code.length && enabled
                    val outline = MaterialTheme.colorScheme.outlineVariant
                    Surface(
                        shape = MaterialTheme.shapes.small,
                        color = MaterialTheme.colorScheme.surfaceContainer,
                        border = BorderStroke(
                            width = if (active) 2.dp else 1.dp,
                            color = if (active) MaterialTheme.colorScheme.primary else outline,
                        ),
                        modifier = Modifier
                            .weight(1f)
                            .height(64.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Text(
                                text = char?.toString() ?: "",
                                style = MaterialTheme.typography.headlineMedium,
                                textAlign = TextAlign.Center,
                            )
                        }
                    }
                }
            }
        },
    )
}

// --- profile -------------------------------------------------------------------------

@Composable
fun ProfileScreen(
    uiState: ProfileUiState,
    onNameChange: (String) -> Unit,
    onSave: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthLayout(
        eyebrow = stringResource(R.string.auth_eyebrow),
        title = stringResource(R.string.profile_title),
        body = stringResource(R.string.profile_body),
        modifier = modifier,
    ) {
        OutlinedTextField(
            value = uiState.name,
            onValueChange = onNameChange,
            label = { Text(stringResource(R.string.profile_name_label)) },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Words,
                imeAction = ImeAction.Done,
            ),
            keyboardActions = KeyboardActions(onDone = { onSave() }),
            modifier = Modifier
                .fillMaxWidth()
                .testTag("display-name"),
        )
        FormMessage(uiState.error)
        MealthPrimaryButton(
            text = progressLabel(uiState.isSaving, stringResource(R.string.profile_continue)),
            onClick = onSave,
            enabled = uiState.canSave,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

// --- recovery ------------------------------------------------------------------------

@Composable
fun RecoveryScreen(
    uiState: RecoveryUiState,
    onIdentifierChange: (String) -> Unit,
    onCodeChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    AuthLayout(
        eyebrow = stringResource(R.string.auth_eyebrow),
        title = stringResource(R.string.recovery_title),
        body = stringResource(R.string.recovery_body),
        onBack = onBack,
        modifier = modifier,
    ) {
        OutlinedTextField(
            value = uiState.identifier,
            onValueChange = onIdentifierChange,
            label = { Text(stringResource(R.string.auth_identifier_label)) },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = uiState.code,
            onValueChange = onCodeChange,
            label = { Text(stringResource(R.string.recovery_code_label)) },
            placeholder = { Text("XXXX-XXXX-XXXX") },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Characters,
                keyboardType = KeyboardType.Password,
                imeAction = ImeAction.Done,
            ),
            keyboardActions = KeyboardActions(onDone = { onSubmit() }),
            modifier = Modifier.fillMaxWidth(),
        )
        FormMessage(uiState.error)
        MealthPrimaryButton(
            text = progressLabel(uiState.isSubmitting, stringResource(R.string.recovery_submit)),
            onClick = onSubmit,
            enabled = uiState.canSubmit,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun VerifyScreenPreview() {
    MealthTheme {
        VerifyScreen(
            uiState = VerifyUiState(destination = "a••••@example.com", code = "1234", resendInSeconds = 18),
            onCodeChange = {},
            onVerify = {},
            onResend = {},
            onBack = {},
        )
    }
}
