package com.mealth.app.testing

import com.mealth.app.core.common.AppResult
import com.mealth.app.domain.model.ServerStatus
import com.mealth.app.domain.repository.SystemStatusRepository
import com.mealth.app.domain.repository.UserPreferencesRepository
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow

class FakeSystemStatusRepository : SystemStatusRepository {
    var nextResult: CompletableDeferred<AppResult<ServerStatus>> = CompletableDeferred()
    var calls = 0
        private set

    override suspend fun getServerStatus(): AppResult<ServerStatus> {
        calls++
        return nextResult.await()
    }
}

class FakeUserPreferencesRepository : UserPreferencesRepository {
    private val completed = MutableStateFlow(false)
    override val onboardingCompleted: Flow<Boolean> = completed

    override suspend fun setOnboardingCompleted() {
        completed.value = true
    }
}
