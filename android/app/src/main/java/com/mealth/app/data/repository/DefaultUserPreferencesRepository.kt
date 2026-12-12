package com.mealth.app.data.repository

import com.mealth.app.data.local.UserPreferencesDataSource
import com.mealth.app.domain.repository.UserPreferencesRepository
import javax.inject.Inject
import kotlinx.coroutines.flow.Flow

class DefaultUserPreferencesRepository @Inject constructor(private val dataSource: UserPreferencesDataSource) :
    UserPreferencesRepository {
    override val onboardingCompleted: Flow<Boolean> = dataSource.onboardingCompleted

    override suspend fun setOnboardingCompleted() = dataSource.setOnboardingCompleted()
}
