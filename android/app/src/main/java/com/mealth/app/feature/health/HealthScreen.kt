package com.mealth.app.feature.health

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.FeatureFoundation
import kotlinx.serialization.Serializable

@Serializable
data object HealthRoute

fun NavGraphBuilder.healthScreen() {
    composable<HealthRoute> { HealthScreen() }
}

/** Foundation only: the Health experience is built in its own milestone (docs/IMPLEMENTATION_ROADMAP.md). */
@Composable
fun HealthScreen(modifier: Modifier = Modifier) {
    FeatureFoundation(
        icon = Icons.Outlined.FavoriteBorder,
        title = stringResource(R.string.health_title),
        body = stringResource(R.string.health_body),
        footnote = stringResource(R.string.coming_soon),
        modifier = modifier,
    )
}
