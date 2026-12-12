package com.mealth.app.core.designsystem.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Shapes
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** Spacing scale (4dp base). Use these instead of literal dp values in feature code. */
@Immutable
data class MealthSpacing(
    val xxs: Dp = 4.dp,
    val xs: Dp = 8.dp,
    val sm: Dp = 12.dp,
    val md: Dp = 16.dp,
    val lg: Dp = 24.dp,
    val xl: Dp = 32.dp,
    val xxl: Dp = 48.dp,
    val xxxl: Dp = 64.dp,
    /** Horizontal margin of a screen's content. */
    val screenGutter: Dp = 24.dp,
)

/** Sizes that keep the interface comfortable for older users and motor impairments. */
@Immutable
data class MealthSizing(
    /** Minimum height of primary actions (Material's 48dp minimum, raised for seniors). */
    val primaryActionHeight: Dp = 56.dp,
    val minTouchTarget: Dp = 48.dp,
    val iconMedium: Dp = 24.dp,
    val iconLarge: Dp = 32.dp,
    /** Maximum width of reading content on large screens and foldables. */
    val readingWidth: Dp = 640.dp,
)

/** Soft, generous radii: Mealth surfaces feel calm, never boxy. */
val MealthShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(20.dp),
    large = RoundedCornerShape(28.dp),
    extraLarge = RoundedCornerShape(36.dp),
)

internal val LocalMealthSpacing = staticCompositionLocalOf { MealthSpacing() }
internal val LocalMealthSizing = staticCompositionLocalOf { MealthSizing() }
