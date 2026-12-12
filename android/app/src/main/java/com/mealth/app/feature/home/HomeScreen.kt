package com.mealth.app.feature.home

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.tooling.preview.Preview
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.common.messageRes
import com.mealth.app.core.designsystem.component.AskBar
import com.mealth.app.core.designsystem.component.ErrorNotice
import com.mealth.app.core.designsystem.component.StatusLine
import com.mealth.app.core.designsystem.component.StatusTone
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.domain.model.ServerStatus
import kotlinx.serialization.Serializable

@Serializable
data object HomeRoute

fun NavGraphBuilder.homeScreen(onAskClick: () -> Unit) {
    composable<HomeRoute> {
        val viewModel: HomeViewModel = hiltViewModel()
        val uiState by viewModel.uiState.collectAsStateWithLifecycle()
        HomeScreen(uiState = uiState, onAskClick = onAskClick, onRetry = viewModel::refresh)
    }
}

@Composable
fun HomeScreen(uiState: HomeUiState, onAskClick: () -> Unit, onRetry: () -> Unit, modifier: Modifier = Modifier) {
    Column(
        verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.lg),
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = MealthTheme.spacing.screenGutter)
            .padding(top = MealthTheme.spacing.xxl, bottom = MealthTheme.spacing.xl)
            .widthIn(max = MealthTheme.sizing.readingWidth),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs)) {
            Text(
                text = stringResource(R.string.home_greeting),
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(
                text = stringResource(R.string.home_prompt),
                style = MaterialTheme.typography.headlineLarge,
                modifier = Modifier.semantics { heading() },
            )
        }
        AskBar(placeholder = stringResource(R.string.home_ask_placeholder), onClick = onAskClick)
        ConnectionSection(connection = uiState.connection, onRetry = onRetry)
    }
}

@Composable
private fun ConnectionSection(connection: ConnectionState, onRetry: () -> Unit) {
    when (connection) {
        ConnectionState.Checking -> StatusLine(
            text = stringResource(R.string.home_connection_checking),
            tone = StatusTone.Pending,
        )
        is ConnectionState.Connected -> StatusLine(
            text = stringResource(
                R.string.home_connection_ok,
                connection.status.serviceName,
                connection.status.version,
            ),
            tone = StatusTone.Positive,
        )
        is ConnectionState.Failed -> ErrorNotice(
            message = stringResource(connection.error.messageRes()),
            actionLabel = stringResource(R.string.retry),
            onAction = onRetry,
        )
    }
}

@Preview(showBackground = true)
@Composable
private fun HomeScreenPreview() {
    MealthTheme {
        HomeScreen(
            uiState = HomeUiState(
                ConnectionState.Connected(ServerStatus("Mealth API", "0.1.0", "v1")),
            ),
            onAskClick = {},
            onRetry = {},
        )
    }
}
