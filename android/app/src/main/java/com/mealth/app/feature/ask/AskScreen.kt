package com.mealth.app.feature.ask

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.FeatureFoundation
import kotlinx.serialization.Serializable

@Serializable
data object AskRoute

fun NavGraphBuilder.askScreen() {
    composable<AskRoute> { AskScreen() }
}

/** Foundation only: the Ask experience is built in its own milestone (docs/IMPLEMENTATION_ROADMAP.md). */
@Composable
fun AskScreen(modifier: Modifier = Modifier) {
    FeatureFoundation(
        icon = Icons.Outlined.AutoAwesome,
        title = stringResource(R.string.ask_title),
        body = stringResource(R.string.ask_body),
        footnote = stringResource(R.string.coming_soon),
        modifier = modifier,
    )
}
