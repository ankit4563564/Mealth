package com.mealth.app.domain.usecase

import com.mealth.app.domain.repository.UserPreferencesRepository
import javax.inject.Inject
import kotlinx.coroutines.flow.Flow

class ObserveOnboardingCompletedUseCase @Inject constructor(private val repository: UserPreferencesRepository) {
    operator fun invoke(): Flow<Boolean> = repository.onboardingCompleted
}

class CompleteOnboardingUseCase @Inject constructor(private val repository: UserPreferencesRepository) {
    suspend operator fun invoke() = repository.setOnboardingCompleted()
}
