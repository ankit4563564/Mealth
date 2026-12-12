package com.mealth.app.feature.onboarding

import com.mealth.app.domain.usecase.CompleteOnboardingUseCase
import com.mealth.app.testing.FakeUserPreferencesRepository
import com.mealth.app.testing.MainDispatcherRule
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class OnboardingViewModelTest {
    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    @Test
    fun `get started persists completion before signalling navigation`() = runTest {
        val preferences = FakeUserPreferencesRepository()
        val viewModel = OnboardingViewModel(CompleteOnboardingUseCase(preferences))
        assertFalse(viewModel.uiState.value.isCompleted)

        viewModel.onGetStarted()

        assertTrue(preferences.onboardingCompleted.first())
        assertTrue(viewModel.uiState.value.isCompleted)
        assertFalse(viewModel.uiState.value.isSaving)
    }
}
