package com.mealth.app.core.designsystem.component

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.mealth.app.core.designsystem.theme.MealthTheme

enum class StatusTone { Positive, Pending, Attention }

/**
 * A quiet, single-line status (a coloured dot plus text) for information that should be
 * visible without demanding attention. The dot is decorative; the text carries meaning,
 * so colour is never the only signal.
 */
@Composable
fun StatusLine(text: String, tone: StatusTone, modifier: Modifier = Modifier) {
    val dotColor: Color = when (tone) {
        StatusTone.Positive -> MaterialTheme.colorScheme.tertiary
        StatusTone.Pending -> MaterialTheme.colorScheme.outline
        StatusTone.Attention -> MaterialTheme.colorScheme.error
    }
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs),
        modifier = modifier,
    ) {
        Box(
            Modifier
                .size(10.dp)
                .background(dotColor, CircleShape),
        )
        Text(
            text = text,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
