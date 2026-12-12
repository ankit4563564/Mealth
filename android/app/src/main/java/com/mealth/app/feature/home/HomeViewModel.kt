package com.mealth.app.feature.home

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.domain.model.ServerStatus
import com.mealth.app.domain.usecase.GetServerStatusUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** Connection to the Mealth service, shown quietly on Home. */
sealed interface ConnectionState {
    data object Checking : ConnectionState
    data class Connected(val status: ServerStatus) : ConnectionState
    data class Failed(val error: AppError) : ConnectionState
}

data class HomeUiState(val connection: ConnectionState = ConnectionState.Checking)

@HiltViewModel
class HomeViewModel @Inject constructor(private val getServerStatus: GetServerStatusUseCase) : ViewModel() {
    private val _uiState = MutableStateFlow(HomeUiState())
    val uiState: StateFlow<HomeUiState> = _uiState.asStateFlow()

    private var refreshJob: Job? = null

    init {
        refresh()
    }

    fun refresh() {
        refreshJob?.cancel()
        _uiState.value = HomeUiState(ConnectionState.Checking)
        refreshJob = viewModelScope.launch {
            val connection = when (val result = getServerStatus()) {
                is AppResult.Success -> ConnectionState.Connected(result.value)
                is AppResult.Failure -> ConnectionState.Failed(result.error)
            }
            _uiState.value = HomeUiState(connection)
        }
    }
}
