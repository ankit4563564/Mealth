package com.mealth.app.core.designsystem.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable

internal val LightColors: ColorScheme = lightColorScheme(
    primary = MealthPalette.IndigoDeep,
    onPrimary = MealthPalette.WarmIvory,
    primaryContainer = MealthPalette.Lavender,
    onPrimaryContainer = MealthPalette.MidnightIndigo,
    inversePrimary = MealthPalette.Lavender,
    secondary = MealthPalette.MidnightIndigo,
    onSecondary = MealthPalette.WarmIvory,
    secondaryContainer = MealthPalette.IvorySunken,
    onSecondaryContainer = MealthPalette.MidnightIndigo,
    tertiary = MealthPalette.MintDeep,
    onTertiary = MealthPalette.WarmIvory,
    tertiaryContainer = MealthPalette.SoftMint,
    onTertiaryContainer = MealthPalette.MidnightIndigo,
    background = MealthPalette.WarmIvory,
    onBackground = MealthPalette.Ink,
    surface = MealthPalette.WarmIvory,
    onSurface = MealthPalette.Ink,
    surfaceVariant = MealthPalette.IvorySunken,
    onSurfaceVariant = MealthPalette.InkMuted,
    surfaceContainerLowest = MealthPalette.IvoryRaised,
    surfaceContainerLow = MealthPalette.IvoryRaised,
    surfaceContainer = MealthPalette.IvoryRaised,
    surfaceContainerHigh = MealthPalette.IvorySunken,
    surfaceContainerHighest = MealthPalette.IvorySunken,
    inverseSurface = MealthPalette.MidnightIndigo,
    inverseOnSurface = MealthPalette.WarmIvory,
    outline = MealthPalette.InkMuted,
    outlineVariant = MealthPalette.IvoryLine,
    error = MealthPalette.Coral,
    onError = MealthPalette.WarmIvory,
    errorContainer = MealthPalette.CoralSoft,
    onErrorContainer = MealthPalette.MidnightIndigo,
)

internal val DarkColors: ColorScheme = darkColorScheme(
    primary = MealthPalette.Lavender,
    onPrimary = MealthPalette.MidnightIndigo,
    primaryContainer = MealthPalette.IndigoNight,
    onPrimaryContainer = MealthPalette.Lavender,
    inversePrimary = MealthPalette.IndigoDeep,
    secondary = MealthPalette.WarmIvory,
    onSecondary = MealthPalette.MidnightIndigo,
    secondaryContainer = MealthPalette.NightHigh,
    onSecondaryContainer = MealthPalette.WarmIvory,
    tertiary = MealthPalette.SoftMint,
    onTertiary = MealthPalette.MidnightIndigo,
    tertiaryContainer = MealthPalette.MintDeep,
    onTertiaryContainer = MealthPalette.SoftMint,
    background = MealthPalette.MidnightIndigo,
    onBackground = MealthPalette.WarmIvory,
    surface = MealthPalette.MidnightIndigo,
    onSurface = MealthPalette.WarmIvory,
    surfaceVariant = MealthPalette.NightHigh,
    onSurfaceVariant = MealthPalette.MistText,
    surfaceContainerLowest = MealthPalette.MidnightIndigo,
    surfaceContainerLow = MealthPalette.NightRaised,
    surfaceContainer = MealthPalette.NightRaised,
    surfaceContainerHigh = MealthPalette.NightHigh,
    surfaceContainerHighest = MealthPalette.NightHigh,
    inverseSurface = MealthPalette.WarmIvory,
    inverseOnSurface = MealthPalette.MidnightIndigo,
    outline = MealthPalette.MistText,
    outlineVariant = MealthPalette.NightLine,
    error = MealthPalette.CoralNight,
    onError = MealthPalette.MidnightIndigo,
    errorContainer = MealthPalette.Coral,
    onErrorContainer = MealthPalette.WarmIvory,
)

/**
 * The single entry point for Mealth styling. Dynamic colour is intentionally not used:
 * the brand palette is part of the product's identity and its contrast is verified.
 */
@Composable
fun MealthTheme(darkTheme: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    CompositionLocalProvider(
        LocalMealthSpacing provides MealthSpacing(),
        LocalMealthSizing provides MealthSizing(),
    ) {
        MaterialTheme(
            colorScheme = if (darkTheme) DarkColors else LightColors,
            typography = MealthTypography,
            shapes = MealthShapes,
            content = content,
        )
    }
}

/** Access Mealth-specific tokens alongside MaterialTheme: `MealthTheme.spacing.md`. */
object MealthTheme {
    val spacing: MealthSpacing
        @Composable @ReadOnlyComposable
        get() = LocalMealthSpacing.current

    val sizing: MealthSizing
        @Composable @ReadOnlyComposable
        get() = LocalMealthSizing.current
}
