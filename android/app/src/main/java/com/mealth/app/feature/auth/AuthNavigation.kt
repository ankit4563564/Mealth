package com.mealth.app.feature.auth

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.mealth.app.R
import com.mealth.app.core.common.UiText
import com.mealth.app.core.session.SignOutReason
import com.mealth.app.feature.onboarding.OnboardingRoute
import com.mealth.app.feature.onboarding.onboardingScreen
import kotlinx.serialization.Serializable

@Serializable
data object SignInRoute

@Serializable
data class VerifyRoute(
    val identifier: String,
    val challengeId: String,
    val destination: String,
    val resendInSeconds: Int,
)

@Serializable
data object RecoveryRoute

/**
 * Everything shown while signed out. Signing in replaces this whole graph with the app
 * (see MealthApp), so nothing here navigates "into" the app.
 */
@Composable
fun AuthFlow(onboardingCompleted: Boolean, signOutReason: SignOutReason, modifier: Modifier = Modifier) {
    val navController: NavHostController = rememberNavController()
    val banner = when (signOutReason) {
        SignOutReason.SessionExpired -> UiText.Res(R.string.auth_session_expired)
        SignOutReason.SessionRevoked -> UiText.Res(R.string.auth_session_revoked)
        SignOutReason.StorageUnavailable -> UiText.Res(R.string.auth_storage_reset)
        SignOutReason.None, SignOutReason.UserSignedOut -> null
    }
    NavHost(
        navController = navController,
        startDestination = if (onboardingCompleted) SignInRoute else OnboardingRoute,
        modifier = modifier,
    ) {
        onboardingScreen(
            onFinished = {
                navController.navigate(SignInRoute) { popUpTo(OnboardingRoute) { inclusive = true } }
            },
        )
        composable<SignInRoute> {
            val viewModel: SignInViewModel = hiltViewModel()
            val uiState by viewModel.uiState.collectAsStateWithLifecycle()
            LaunchedEffect(uiState.sentChallenge) {
                val challenge = uiState.sentChallenge ?: return@LaunchedEffect
                navController.navigate(
                    VerifyRoute(
                        identifier = uiState.identifier,
                        challengeId = challenge.challengeId,
                        destination = challenge.destinationMasked,
                        resendInSeconds = challenge.resendAvailableInSeconds,
                    ),
                )
                viewModel.onNavigated()
            }
            SignInScreen(
                uiState = uiState,
                banner = banner,
                onIdentifierChange = viewModel::onIdentifierChange,
                onSubmit = viewModel::onSubmit,
                onUseRecovery = { navController.navigate(RecoveryRoute) },
            )
        }
        composable<VerifyRoute> { entry ->
            val route = entry.toRoute<VerifyRoute>()
            val viewModel = hiltViewModel<VerifyViewModel, VerifyViewModel.Factory>(
                creationCallback = { factory ->
                    factory.create(
                        VerifyArgs(route.identifier, route.challengeId, route.destination, route.resendInSeconds),
                    )
                },
            )
            val uiState by viewModel.uiState.collectAsStateWithLifecycle()
            VerifyScreen(
                uiState = uiState,
                onCodeChange = viewModel::onCodeChange,
                onVerify = viewModel::onVerify,
                onResend = viewModel::onResend,
                onBack = { navController.popBackStack() },
            )
        }
        composable<RecoveryRoute> {
            val viewModel: RecoveryViewModel = hiltViewModel()
            val uiState by viewModel.uiState.collectAsStateWithLifecycle()
            RecoveryScreen(
                uiState = uiState,
                onIdentifierChange = viewModel::onIdentifierChange,
                onCodeChange = viewModel::onCodeChange,
                onSubmit = viewModel::onSubmit,
                onBack = { navController.popBackStack() },
            )
        }
    }
}

/** Shown once after the first sign-in, before the app, when the account has no name. */
@Composable
fun ProfileSetup(modifier: Modifier = Modifier) {
    val viewModel: ProfileViewModel = hiltViewModel()
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()
    ProfileScreen(
        uiState = uiState,
        onNameChange = viewModel::onNameChange,
        onSave = viewModel::onSave,
        modifier = modifier,
    )
}
