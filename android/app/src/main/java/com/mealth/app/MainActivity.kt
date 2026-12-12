package com.mealth.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.core.navigation.MealthApp
import com.mealth.app.core.session.SessionState
import com.mealth.app.feature.auth.AuthFlow
import com.mealth.app.feature.auth.ProfileSetup
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        val splashScreen = installSplashScreen()
        super.onCreate(savedInstanceState)
        splashScreen.setKeepOnScreenCondition { viewModel.uiState.value is MainUiState.Loading }
        enableEdgeToEdge()
        setContent {
            val uiState by viewModel.uiState.collectAsStateWithLifecycle()
            MealthTheme {
                when (val ready = uiState) {
                    MainUiState.Loading -> Unit
                    is MainUiState.Ready -> when (val session = ready.session) {
                        is SessionState.SignedOut -> AuthFlow(
                            onboardingCompleted = ready.onboardingCompleted,
                            signOutReason = session.reason,
                        )
                        is SessionState.SignedIn ->
                            if (ready.needsProfile) {
                                ProfileSetup()
                            } else {
                                // Keyed by session so a new sign-in starts with fresh screens.
                                key(session.sessionId) { MealthApp() }
                            }
                    }
                }
            }
        }
    }
}
