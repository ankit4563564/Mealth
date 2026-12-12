package com.mealth.app.feature.vault

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import com.mealth.app.R
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.data.vault.PendingUpload
import com.mealth.app.domain.model.DocumentCategory
import com.mealth.app.domain.model.DocumentSort
import com.mealth.app.domain.model.DocumentState
import com.mealth.app.domain.model.VaultDocument

fun DocumentCategory?.labelRes(): Int = when (this) {
    DocumentCategory.PRESCRIPTION -> R.string.category_prescription
    DocumentCategory.LAB_REPORT -> R.string.category_lab_report
    DocumentCategory.IMAGING_REPORT -> R.string.category_imaging_report
    DocumentCategory.CONSULTATION_NOTE -> R.string.category_consultation_note
    DocumentCategory.DISCHARGE_SUMMARY -> R.string.category_discharge_summary
    DocumentCategory.VACCINATION_RECORD -> R.string.category_vaccination_record
    DocumentCategory.INVESTIGATION_ORDER -> R.string.category_investigation_order
    DocumentCategory.REFERRAL -> R.string.category_referral
    DocumentCategory.MEDICAL_BILL -> R.string.category_medical_bill
    DocumentCategory.OTHER -> R.string.category_other
    null -> R.string.vault_uncategorised
}

fun DocumentState.labelRes(): Int = when (this) {
    DocumentState.UPLOADING -> R.string.vault_state_uploading
    DocumentState.UPLOADED -> R.string.vault_state_uploaded
    DocumentState.READING -> R.string.vault_state_reading
    DocumentState.CLASSIFYING -> R.string.vault_state_classifying
    DocumentState.EXTRACTING -> R.string.vault_state_extracting
    DocumentState.PARTIALLY_PROCESSED -> R.string.vault_state_partial
    DocumentState.SEARCHABLE -> R.string.vault_state_searchable
    DocumentState.AWAITING_VERIFICATION -> R.string.vault_state_awaiting
    DocumentState.VERIFIED -> R.string.vault_state_verified
    DocumentState.FAILED -> R.string.vault_state_failed
}

fun DocumentSort.labelRes(): Int = when (this) {
    DocumentSort.NEWEST -> R.string.vault_sort_newest
    DocumentSort.OLDEST -> R.string.vault_sort_oldest
    DocumentSort.DOCUMENT_DATE -> R.string.vault_sort_document_date
    DocumentSort.TITLE -> R.string.vault_sort_title
}

/** "2026-03-14T10:22:01Z" → "2026-03-14"; dates stay ISO so they are unambiguous everywhere. */
fun String.isoDay(): String = take(10)

fun formatSize(bytes: Long): String = when {
    bytes >= 1024 * 1024 -> "%.1f MB".format(bytes / (1024.0 * 1024.0))
    bytes >= 1024 -> "${bytes / 1024} KB"
    else -> "$bytes B"
}

@Composable
fun DocumentRow(document: VaultDocument, memberName: String?, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Surface(
        onClick = onClick,
        shape = MaterialTheme.shapes.medium,
        tonalElevation = MealthTheme.spacing.xxs / 4,
        modifier = modifier.fillMaxWidth(),
    ) {
        Row(
            horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm),
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(MealthTheme.spacing.md),
        ) {
            Icon(
                imageVector = when {
                    document.state == DocumentState.FAILED -> Icons.Outlined.ErrorOutline
                    document.isPdf -> Icons.Outlined.Description
                    else -> Icons.Outlined.Image
                },
                contentDescription = null,
                tint = if (document.state == DocumentState.FAILED) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.primary
                },
                modifier = Modifier.size(MealthTheme.sizing.iconMedium),
            )
            Column(
                verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xxs),
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    text = document.title,
                    style = MaterialTheme.typography.titleMedium,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                val meta = listOfNotNull(
                    memberName,
                    stringResource(document.category.labelRes()),
                    (document.documentDate ?: document.createdAt.isoDay()),
                ).joinToString(" · ")
                Text(
                    meta,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                val status = if (document.needsReview > 0) {
                    pluralStringResource(R.plurals.vault_review_count, document.needsReview, document.needsReview)
                } else {
                    stringResource(document.state.labelRes())
                }
                Text(
                    text = status,
                    style = MaterialTheme.typography.labelMedium,
                    color = when {
                        document.state == DocumentState.FAILED -> MaterialTheme.colorScheme.error
                        document.needsReview > 0 -> MaterialTheme.colorScheme.tertiary
                        else -> MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
            }
        }
    }
}

@Composable
fun UploadRow(
    upload: PendingUpload,
    onRetry: () -> Unit,
    onCancel: () -> Unit,
    onUploadAnyway: () -> Unit,
    onOpenExisting: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        shape = MaterialTheme.shapes.medium,
        tonalElevation = MealthTheme.spacing.xxs / 4,
        modifier = modifier.fillMaxWidth(),
    ) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs),
            modifier = Modifier.padding(MealthTheme.spacing.md),
        ) {
            Text(
                upload.displayName,
                style = MaterialTheme.typography.titleSmall,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            val label = when (upload.state) {
                PendingUpload.State.QUEUED -> stringResource(R.string.vault_upload_queued)
                PendingUpload.State.UPLOADING -> stringResource(
                    R.string.vault_upload_progress,
                    (upload.progress * 100).toInt(),
                )
                PendingUpload.State.FAILED -> upload.errorMessage ?: stringResource(R.string.vault_upload_failed)
                PendingUpload.State.DUPLICATE -> stringResource(R.string.vault_upload_duplicate)
            }
            Text(
                text = "$label · ${formatSize(upload.sizeBytes)}",
                style = MaterialTheme.typography.bodySmall,
                color = if (upload.state == PendingUpload.State.FAILED) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )
            if (upload.state == PendingUpload.State.UPLOADING || upload.state == PendingUpload.State.QUEUED) {
                LinearProgressIndicator(progress = { upload.progress }, modifier = Modifier.fillMaxWidth())
            }
            Row(horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs)) {
                when (upload.state) {
                    PendingUpload.State.FAILED -> TextButton(onClick = onRetry) {
                        Text(stringResource(R.string.vault_upload_retry))
                    }
                    PendingUpload.State.DUPLICATE -> {
                        upload.duplicateOf?.let { existing ->
                            TextButton(onClick = { onOpenExisting(existing) }) {
                                Text(stringResource(R.string.vault_upload_open_existing))
                            }
                        }
                        TextButton(onClick = onUploadAnyway) { Text(stringResource(R.string.vault_upload_anyway)) }
                    }
                    else -> Unit
                }
                TextButton(onClick = onCancel) { Text(stringResource(R.string.vault_upload_cancel)) }
            }
        }
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) {
    Text(text, style = MaterialTheme.typography.titleMedium, modifier = modifier.padding(top = MealthTheme.spacing.xs))
}

@Composable
fun ClickableLabel(text: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Text(
        text = text,
        style = MaterialTheme.typography.labelLarge,
        color = MaterialTheme.colorScheme.primary,
        modifier = modifier.clickable(onClick = onClick).padding(MealthTheme.spacing.xs),
    )
}
