package com.mealth.app.feature.onboarding

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.tooling.preview.Preview
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.MealthPrimaryButton
import com.mealth.app.core.designsystem.theme.MealthTheme
import kotlinx.serialization.Serializable

@Serializable
data object OnboardingRoute

fun NavGraphBuilder.onboardingScreen(onFinished: () -> Unit) {
    composable<OnboardingRoute> {
        val viewModel: OnboardingViewModel = hiltViewModel()
        val uiState by viewModel.uiState.collectAsStateWithLifecycle()
        LaunchedEffect(uiState.isCompleted) {
            if (uiState.isCompleted) onFinished()
        }
        OnboardingScreen(uiState = uiState, onGetStarted = viewModel::onGetStarted)
    }
}

@Composable
fun OnboardingScreen(uiState: OnboardingUiState, onGetStarted: () -> Unit, modifier: Modifier = Modifier) {
    Surface(color = MaterialTheme.colorScheme.background, modifier = modifier.fillMaxSize()) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier
                .safeDrawingPadding()
                .padding(horizontal = MealthTheme.spacing.screenGutter)
                .padding(bottom = MealthTheme.spacing.xl),
        ) {
            Spacer(Modifier.weight(1f))
            Text(
                text = stringResource(R.string.onboarding_eyebrow),
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(
                text = stringResource(R.string.onboarding_title),
                style = MaterialTheme.typography.displaySmall,
                modifier = Modifier
                    .widthIn(max = MealthTheme.sizing.readingWidth)
                    .semantics { heading() },
            )
            Text(
                text = stringResource(R.string.onboarding_body),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.widthIn(max = MealthTheme.sizing.readingWidth),
            )
            Spacer(Modifier.weight(0.4f))
            MealthPrimaryButton(
                text = stringResource(R.string.onboarding_cta),
                onClick = onGetStarted,
                enabled = !uiState.isSaving,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun OnboardingScreenPreview() {
    MealthTheme { OnboardingScreen(uiState = OnboardingUiState(), onGetStarted = {}) }
}
