package com.mealth.app.feature.vault

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.FolderShared
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.FeatureFoundation
import kotlinx.serialization.Serializable

@Serializable
data object VaultRoute

fun NavGraphBuilder.vaultScreen() {
    composable<VaultRoute> { VaultScreen() }
}

/** Foundation only: the Vault experience is built in its own milestone (docs/IMPLEMENTATION_ROADMAP.md). */
@Composable
fun VaultScreen(modifier: Modifier = Modifier) {
    FeatureFoundation(
        icon = Icons.Outlined.FolderShared,
        title = stringResource(R.string.vault_title),
        body = stringResource(R.string.vault_body),
        footnote = stringResource(R.string.coming_soon),
        modifier = modifier,
    )
}
