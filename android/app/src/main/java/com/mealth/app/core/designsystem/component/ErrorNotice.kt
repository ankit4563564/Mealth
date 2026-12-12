package com.mealth.app.core.designsystem.component

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import com.mealth.app.core.designsystem.theme.MealthTheme

/**
 * Explains a recoverable problem in plain language and offers one way forward.
 * Announced politely by screen readers when it appears.
 */
@Composable
fun ErrorNotice(message: String, actionLabel: String, onAction: () -> Unit, modifier: Modifier = Modifier) {
    Surface(
        shape = MaterialTheme.shapes.large,
        color = MaterialTheme.colorScheme.errorContainer,
        contentColor = MaterialTheme.colorScheme.onErrorContainer,
        modifier = modifier
            .fillMaxWidth()
            .semantics { liveRegion = LiveRegionMode.Polite },
    ) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier.padding(MealthTheme.spacing.lg),
        ) {
            Text(text = message, style = MaterialTheme.typography.bodyLarge)
            MealthSecondaryButton(text = actionLabel, onClick = onAction)
        }
    }
}
