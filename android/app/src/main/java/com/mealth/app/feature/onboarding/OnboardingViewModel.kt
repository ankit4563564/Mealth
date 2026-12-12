package com.mealth.app.feature.onboarding

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.domain.usecase.CompleteOnboardingUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class OnboardingUiState(
    val isSaving: Boolean = false,
    /** True once the choice is persisted; the screen then navigates away exactly once. */
    val isCompleted: Boolean = false,
)

@HiltViewModel
class OnboardingViewModel @Inject constructor(private val completeOnboarding: CompleteOnboardingUseCase) :
    ViewModel() {
    private val _uiState = MutableStateFlow(OnboardingUiState())
    val uiState: StateFlow<OnboardingUiState> = _uiState.asStateFlow()

    fun onGetStarted() {
        if (_uiState.value.isSaving || _uiState.value.isCompleted) return
        _uiState.update { it.copy(isSaving = true) }
        viewModelScope.launch {
            completeOnboarding()
            _uiState.update { it.copy(isSaving = false, isCompleted = true) }
        }
    }
}
