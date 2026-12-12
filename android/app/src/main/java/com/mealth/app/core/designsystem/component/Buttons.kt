package com.mealth.app.core.designsystem.component

import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.mealth.app.core.designsystem.theme.MealthTheme

private val ButtonPadding = PaddingValues(horizontal = 28.dp, vertical = 14.dp)

/** The one emphasised action on a screen. Pill-shaped, at least 56dp tall. */
@Composable
fun MealthPrimaryButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    Button(
        onClick = onClick,
        enabled = enabled,
        shape = MaterialTheme.shapes.extraLarge,
        contentPadding = ButtonPadding,
        modifier = modifier.heightIn(min = MealthTheme.sizing.primaryActionHeight),
    ) {
        Text(text = text, style = MaterialTheme.typography.labelLarge)
    }
}

/** A supporting action, visually quieter than [MealthPrimaryButton]. */
@Composable
fun MealthSecondaryButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        shape = MaterialTheme.shapes.extraLarge,
        contentPadding = ButtonPadding,
        modifier = modifier.heightIn(min = MealthTheme.sizing.minTouchTarget),
    ) {
        Text(text = text, style = MaterialTheme.typography.labelLarge)
    }
}
