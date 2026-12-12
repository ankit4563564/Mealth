package com.mealth.app.feature.home

import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.domain.model.ServerStatus
import com.mealth.app.domain.usecase.GetServerStatusUseCase
import com.mealth.app.testing.FakeSystemStatusRepository
import com.mealth.app.testing.MainDispatcherRule
import kotlinx.coroutines.CompletableDeferred
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class HomeViewModelTest {
    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val repository = FakeSystemStatusRepository()
    private val status = ServerStatus(serviceName = "Mealth API", version = "0.1.0", apiVersion = "v1")

    @Test
    fun `starts checking, then shows the connected server`() {
        val viewModel = HomeViewModel(GetServerStatusUseCase(repository))
        assertEquals(ConnectionState.Checking, viewModel.uiState.value.connection)

        repository.nextResult.complete(AppResult.Success(status))

        assertEquals(ConnectionState.Connected(status), viewModel.uiState.value.connection)
    }

    @Test
    fun `shows the failure and recovers on retry`() {
        val viewModel = HomeViewModel(GetServerStatusUseCase(repository))
        repository.nextResult.complete(AppResult.Failure(AppError.Network))
        assertEquals(ConnectionState.Failed(AppError.Network), viewModel.uiState.value.connection)

        repository.nextResult = CompletableDeferred()
        viewModel.refresh()
        assertEquals(ConnectionState.Checking, viewModel.uiState.value.connection)

        repository.nextResult.complete(AppResult.Success(status))
        assertEquals(ConnectionState.Connected(status), viewModel.uiState.value.connection)
        assertEquals(2, repository.calls)
    }
}
