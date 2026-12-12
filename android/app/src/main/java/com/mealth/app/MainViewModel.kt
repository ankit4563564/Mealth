package com.mealth.app

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.domain.usecase.ObserveOnboardingCompletedUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn

sealed interface MainUiState {
    /** Startup state is being read; the splash screen stays visible. */
    data object Loading : MainUiState
    data class Ready(val onboardingCompleted: Boolean) : MainUiState
}

@HiltViewModel
class MainViewModel @Inject constructor(observeOnboardingCompleted: ObserveOnboardingCompletedUseCase) : ViewModel() {
    val uiState: StateFlow<MainUiState> = observeOnboardingCompleted()
        .map<Boolean, MainUiState> { MainUiState.Ready(onboardingCompleted = it) }
        .stateIn(viewModelScope, SharingStarted.Eagerly, MainUiState.Loading)
}
