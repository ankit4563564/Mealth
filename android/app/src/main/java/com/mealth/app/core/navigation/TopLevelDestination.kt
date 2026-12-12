package com.mealth.app.core.navigation

import androidx.annotation.StringRes
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.FolderShared
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.FavoriteBorder
import androidx.compose.material.icons.outlined.FolderShared
import androidx.compose.material.icons.outlined.Groups
import androidx.compose.material.icons.outlined.Home
import androidx.compose.ui.graphics.vector.ImageVector
import com.mealth.app.R
import com.mealth.app.feature.ask.AskRoute
import com.mealth.app.feature.family.FamilyRoute
import com.mealth.app.feature.health.HealthRoute
import com.mealth.app.feature.home.HomeRoute
import com.mealth.app.feature.vault.VaultRoute
import kotlin.reflect.KClass

/** Destinations reachable from the bottom navigation bar, in display order. */
enum class TopLevelDestination(
    val route: Any,
    val routeClass: KClass<*>,
    val selectedIcon: ImageVector,
    val unselectedIcon: ImageVector,
    @StringRes val labelRes: Int,
) {
    HOME(HomeRoute, HomeRoute::class, Icons.Filled.Home, Icons.Outlined.Home, R.string.nav_home),
    FAMILY(FamilyRoute, FamilyRoute::class, Icons.Filled.Groups, Icons.Outlined.Groups, R.string.nav_family),
    ASK(AskRoute, AskRoute::class, Icons.Filled.AutoAwesome, Icons.Outlined.AutoAwesome, R.string.nav_ask),
    VAULT(VaultRoute, VaultRoute::class, Icons.Filled.FolderShared, Icons.Outlined.FolderShared, R.string.nav_vault),
    HEALTH(HealthRoute, HealthRoute::class, Icons.Filled.Favorite, Icons.Outlined.FavoriteBorder, R.string.nav_health),
}
