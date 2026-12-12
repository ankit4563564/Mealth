package com.mealth.app.core.navigation

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import com.mealth.app.feature.ask.AskRoute
import com.mealth.app.feature.ask.askScreen
import com.mealth.app.feature.family.familyScreen
import com.mealth.app.feature.health.healthScreen
import com.mealth.app.feature.home.HomeRoute
import com.mealth.app.feature.home.homeScreen
import com.mealth.app.feature.onboarding.OnboardingRoute
import com.mealth.app.feature.onboarding.onboardingScreen
import com.mealth.app.feature.vault.vaultScreen

/** The app's navigation graph. Each feature contributes its destinations via an extension. */
@Composable
fun MealthNavHost(navController: NavHostController, startDestination: Any, modifier: Modifier = Modifier) {
    NavHost(navController = navController, startDestination = startDestination, modifier = modifier) {
        onboardingScreen(
            onFinished = {
                navController.navigate(HomeRoute) {
                    popUpTo(OnboardingRoute) { inclusive = true }
                }
            },
        )
        homeScreen(onAskClick = { navController.navigateToTopLevel(AskRoute) })
        familyScreen()
        askScreen()
        vaultScreen()
        healthScreen()
    }
}

/**
 * Switches tabs keeping one copy of each tab and restoring its state. Home is always the
 * root of the tab back stack (onboarding is removed once completed).
 */
fun NavHostController.navigateToTopLevel(route: Any) {
    navigate(route) {
        popUpTo(HomeRoute) { saveState = true }
        launchSingleTop = true
        restoreState = true
    }
}
