package com.mealth.app.domain.repository

import kotlinx.coroutines.flow.Flow

/** Device-local, non-sensitive preferences. */
interface UserPreferencesRepository {
    val onboardingCompleted: Flow<Boolean>

    suspend fun setOnboardingCompleted()
}
