package com.mealth.app.feature.family

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Groups
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.FeatureFoundation
import kotlinx.serialization.Serializable

@Serializable
data object FamilyRoute

fun NavGraphBuilder.familyScreen() {
    composable<FamilyRoute> { FamilyScreen() }
}

/** Foundation only: the Family experience is built in its own milestone (docs/IMPLEMENTATION_ROADMAP.md). */
@Composable
fun FamilyScreen(modifier: Modifier = Modifier) {
    FeatureFoundation(
        icon = Icons.Outlined.Groups,
        title = stringResource(R.string.family_title),
        body = stringResource(R.string.family_body),
        footnote = stringResource(R.string.coming_soon),
        modifier = modifier,
    )
}
