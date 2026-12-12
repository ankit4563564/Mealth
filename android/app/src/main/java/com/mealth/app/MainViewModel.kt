package com.mealth.app

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.core.session.SessionState
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.domain.usecase.ObserveOnboardingCompletedUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn

sealed interface MainUiState {
    /** Startup state is being read; the splash screen stays visible. */
    data object Loading : MainUiState

    data class Ready(val onboardingCompleted: Boolean, val session: SessionState, val needsProfile: Boolean) :
        MainUiState
}

/**
 * Decides what the app shows at the top level. The session is restored synchronously from
 * encrypted storage, so a signed-in user goes straight to the app, offline or not; an
 * expired session is detected on the first API call and brings the user back here.
 */
@HiltViewModel
class MainViewModel @Inject constructor(
    observeOnboardingCompleted: ObserveOnboardingCompletedUseCase,
    auth: AuthRepository,
) : ViewModel() {
    val uiState: StateFlow<MainUiState> = combine(
        observeOnboardingCompleted(),
        auth.sessionState,
        auth.profileRequired,
    ) { onboarded, session, profileRequired ->
        MainUiState.Ready(
            onboardingCompleted = onboarded,
            session = session,
            needsProfile = session is SessionState.SignedIn && profileRequired,
        )
    }.stateIn(viewModelScope, SharingStarted.Eagerly, MainUiState.Loading)
}
