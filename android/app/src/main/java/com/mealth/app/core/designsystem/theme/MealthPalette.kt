package com.mealth.app.core.designsystem.theme

import androidx.compose.ui.graphics.Color

/**
 * The Mealth palette. Brand colours are fixed; supporting tones are derived from them so
 * text always meets WCAG AA contrast (see docs/product/DESIGN_SYSTEM.md).
 */
object MealthPalette {
    // Brand. Indigo is 3.2:1 on Warm Ivory: use it for large or decorative elements only.
    val MidnightIndigo = Color(0xFF171A35)
    val Indigo = Color(0xFF8B78D9)
    val Lavender = Color(0xFFC5B4FF)
    val WarmIvory = Color(0xFFF5F1EA)
    val SoftMint = Color(0xFFDCEFE5)

    // Supporting tones
    /** Indigo deepened for text and filled buttons on light surfaces (6.1:1 on Warm Ivory). */
    val IndigoDeep = Color(0xFF5B4BB0)
    val IndigoNight = Color(0xFF332B66)
    val Ink = MidnightIndigo
    val InkMuted = Color(0xFF4A4D68)
    val IvoryRaised = Color(0xFFFBF9F5)
    val IvorySunken = Color(0xFFEDE7DC)
    val IvoryLine = Color(0xFFDCD4C6)
    val NightRaised = Color(0xFF20244A)
    val NightHigh = Color(0xFF2A2F5A)
    val NightLine = Color(0xFF3B4070)
    val MistText = Color(0xFFCAC6DC)
    val MintDeep = Color(0xFF2F6B4F)
    val Coral = Color(0xFFB3402F)
    val CoralSoft = Color(0xFFF7DDD6)
    val CoralNight = Color(0xFFFFB4A6)
}
