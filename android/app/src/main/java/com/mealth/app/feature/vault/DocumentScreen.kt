package com.mealth.app.feature.vault

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.NavigateBefore
import androidx.compose.material.icons.automirrored.outlined.NavigateNext
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.ErrorNotice
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.domain.model.DocumentCategory
import com.mealth.app.domain.model.DocumentEdit
import com.mealth.app.domain.model.DocumentEvent
import com.mealth.app.domain.model.DocumentState
import com.mealth.app.domain.model.MemberProfile
import com.mealth.app.domain.model.VaultDocumentDetail
import java.time.LocalDate
import java.time.format.DateTimeParseException
import kotlinx.serialization.Serializable

@Serializable
data class DocumentRoute(val familyId: String, val documentId: String)

fun NavGraphBuilder.documentScreen(onBack: () -> Unit) {
    composable<DocumentRoute> { DocumentScreen(onBack = onBack) }
}

private enum class Dialog { EDIT, TAGS, DELETE }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DocumentScreen(onBack: () -> Unit, modifier: Modifier = Modifier, viewModel: DocumentViewModel = hiltViewModel()) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var dialog by rememberSaveable { mutableStateOf<Dialog?>(null) }
    var menuOpen by remember { mutableStateOf(false) }
    val detail = state.detail

    SecureWindow()

    val message = state.message?.resolve()
    LaunchedEffect(message) {
        if (message != null) {
            snackbar.showSnackbar(message)
            viewModel.messageShown()
        }
    }
    LaunchedEffect(state.closed) { if (state.closed) onBack() }

    val saveCopy = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument(detail?.document?.contentType ?: "application/octet-stream"),
    ) { uri -> if (uri != null) viewModel.saveCopy(uri) }

    Scaffold(
        modifier = modifier,
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = { Text(detail?.document?.title.orEmpty(), maxLines = 1) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(
                            Icons.AutoMirrored.Outlined.ArrowBack,
                            contentDescription = stringResource(R.string.doc_back),
                        )
                    }
                },
                actions = {
                    if (detail != null) {
                        Box {
                            IconButton(onClick = { menuOpen = true }) {
                                Icon(Icons.Outlined.MoreVert, contentDescription = stringResource(R.string.doc_more))
                            }
                            DocumentMenu(
                                detail = detail,
                                expanded = menuOpen,
                                onDismiss = { menuOpen = false },
                                onEdit = { dialog = Dialog.EDIT },
                                onTags = { dialog = Dialog.TAGS },
                                onDownload = { saveCopy.launch(detail.originalFilename) },
                                onDelete = { dialog = Dialog.DELETE },
                                onRestore = viewModel::restore,
                                onReprocess = viewModel::reprocess,
                            )
                        }
                    }
                },
            )
        },
    ) { padding ->
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = MealthTheme.spacing.screenGutter, vertical = MealthTheme.spacing.md),
        ) {
            if (state.isWorking || state.isLoading) LinearProgressIndicator(Modifier.fillMaxWidth())
            state.error?.let { ErrorNotice(it.resolve(), stringResource(R.string.doc_preview_retry), viewModel::load) }
            if (detail != null) {
                DocumentBody(
                    state = state,
                    detail = detail,
                    onOpenPreview = viewModel::openPreview,
                    onPage = viewModel::showPage,
                    onRestore = viewModel::restore,
                    onReprocess = viewModel::reprocess,
                )
            }
        }
    }

    if (detail != null) {
        when (dialog) {
            Dialog.EDIT -> EditDialog(
                detail = detail,
                members = state.members,
                onSave = {
                    dialog = null
                    viewModel.edit(it)
                },
                onDismiss = { dialog = null },
            )
            Dialog.TAGS -> TagsDialog(
                tags = detail.document.tags,
                onSave = {
                    dialog = null
                    viewModel.setTags(it)
                },
                onDismiss = { dialog = null },
            )
            Dialog.DELETE -> AlertDialog(
                onDismissRequest = { dialog = null },
                title = { Text(stringResource(R.string.doc_delete_title)) },
                text = { Text(stringResource(R.string.doc_delete_body)) },
                confirmButton = {
                    TextButton(onClick = {
                        dialog = null
                        viewModel.delete()
                    }) { Text(stringResource(R.string.doc_delete)) }
                },
                dismissButton = {
                    TextButton(onClick = { dialog = null }) { Text(stringResource(R.string.doc_cancel)) }
                },
            )
            null -> Unit
        }
    }
}

@Suppress("LongParameterList")
@Composable
private fun DocumentMenu(
    detail: VaultDocumentDetail,
    expanded: Boolean,
    onDismiss: () -> Unit,
    onEdit: () -> Unit,
    onTags: () -> Unit,
    onDownload: () -> Unit,
    onDelete: () -> Unit,
    onRestore: () -> Unit,
    onReprocess: () -> Unit,
) {
    DropdownMenu(expanded = expanded, onDismissRequest = onDismiss) {
        fun item(label: Int, action: () -> Unit): @Composable () -> Unit = {
            DropdownMenuItem(text = { Text(stringResource(label)) }, onClick = {
                onDismiss()
                action()
            })
        }
        if (detail.deleted) {
            if (detail.canDelete) item(R.string.doc_restore, onRestore)()
            return@DropdownMenu
        }
        if (detail.canEdit) {
            item(R.string.doc_edit, onEdit)()
            item(R.string.doc_tags, onTags)()
        }
        item(R.string.doc_download, onDownload)()
        if (detail.canEdit && detail.document.state == DocumentState.FAILED) item(R.string.doc_reprocess, onReprocess)()
        if (detail.canDelete) item(R.string.doc_delete, onDelete)()
    }
}

@Suppress("LongMethod")
@Composable
private fun DocumentBody(
    state: DocumentUiState,
    detail: VaultDocumentDetail,
    onOpenPreview: () -> Unit,
    onPage: (Int) -> Unit,
    onRestore: () -> Unit,
    onReprocess: () -> Unit,
) {
    val document = detail.document
    if (detail.deleted) {
        Surface(color = MaterialTheme.colorScheme.errorContainer, shape = MaterialTheme.shapes.medium) {
            Column(Modifier.padding(MealthTheme.spacing.md)) {
                Text(stringResource(R.string.doc_deleted_banner), color = MaterialTheme.colorScheme.onErrorContainer)
                if (detail.canDelete) TextButton(onClick = onRestore) { Text(stringResource(R.string.doc_restore)) }
            }
        }
    }
    if (document.state == DocumentState.FAILED) {
        Surface(color = MaterialTheme.colorScheme.errorContainer, shape = MaterialTheme.shapes.medium) {
            Column(Modifier.padding(MealthTheme.spacing.md)) {
                Text(
                    detail.failureMessage ?: stringResource(R.string.vault_state_failed),
                    color = MaterialTheme.colorScheme.onErrorContainer,
                )
                if (detail.canEdit && !detail.deleted) {
                    TextButton(onClick = onReprocess) { Text(stringResource(R.string.doc_reprocess)) }
                }
            }
        }
    }

    if (!detail.deleted) PreviewSection(state.preview, onOpenPreview, onPage)

    val category = document.category
    val categoryText = when {
        category == null -> stringResource(R.string.vault_uncategorised)
        detail.classification?.byUser == true || document.categoryConfirmedByUser ->
            stringResource(R.string.doc_category_by_you, stringResource(category.labelRes()))
        detail.classification?.confidence != null -> stringResource(
            R.string.doc_category_suggested,
            stringResource(category.labelRes()),
            ((detail.classification.confidence) * 100).toInt(),
        )
        else -> stringResource(category.labelRes())
    }
    Fact(stringResource(R.string.doc_for), state.memberName ?: "—")
    Fact(stringResource(R.string.doc_category), categoryText)
    Fact(stringResource(R.string.doc_date), document.documentDate ?: stringResource(R.string.doc_date_unknown))
    Fact(stringResource(R.string.doc_added), document.createdAt.isoDay())
    Fact(stringResource(R.string.doc_status), stringResource(document.state.labelRes()))
    Fact(stringResource(R.string.doc_file), "${detail.originalFilename} · ${formatSize(document.sizeBytes)}")
    Fact(
        stringResource(R.string.doc_tags_label),
        document.tags.joinToString(", ").ifEmpty { stringResource(R.string.doc_no_tags) },
    )

    HorizontalDivider()
    SectionTitle(stringResource(R.string.doc_extracted_title))
    Text(
        text = stringResource(
            if (document.state.isWorking || document.state == DocumentState.UPLOADING) {
                R.string.doc_extracted_pending
            } else {
                R.string.doc_extracted_none
            },
        ),
        style = MaterialTheme.typography.bodyMedium,
    )

    state.history?.let { history ->
        HorizontalDivider()
        SectionTitle(stringResource(R.string.doc_versions))
        history.versions.forEach { version ->
            Text(
                stringResource(R.string.doc_version_line, version.number, version.at.isoDay()) +
                    " · ${version.filename} · ${formatSize(version.sizeBytes)}",
                style = MaterialTheme.typography.bodySmall,
            )
        }
        SectionTitle(stringResource(R.string.doc_history))
        history.events.forEach { event ->
            Text("${event.at.isoDay()} · ${event.label()}", style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
private fun PreviewSection(preview: PreviewState, onOpen: () -> Unit, onPage: (Int) -> Unit) {
    Surface(
        shape = MaterialTheme.shapes.medium,
        color = MaterialTheme.colorScheme.surfaceVariant,
        modifier = Modifier.fillMaxWidth().heightIn(min = MealthTheme.spacing.xxxl * 3),
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            modifier = Modifier.padding(MealthTheme.spacing.sm),
        ) {
            when (preview) {
                PreviewState.Idle -> TextButton(onClick = onOpen) { Text(stringResource(R.string.doc_preview)) }
                PreviewState.Loading -> {
                    Text(stringResource(R.string.doc_preview_loading), style = MaterialTheme.typography.bodyMedium)
                    LinearProgressIndicator(Modifier.fillMaxWidth().padding(top = MealthTheme.spacing.xs))
                }
                PreviewState.Failed -> {
                    Text(stringResource(R.string.doc_preview_failed), style = MaterialTheme.typography.bodyMedium)
                    TextButton(onClick = onOpen) { Text(stringResource(R.string.doc_preview_retry)) }
                }
                PreviewState.Unsupported ->
                    Text(stringResource(R.string.doc_preview_unsupported), style = MaterialTheme.typography.bodyMedium)
                is PreviewState.Ready -> {
                    Image(
                        bitmap = preview.bitmap.asImageBitmap(),
                        contentDescription = stringResource(R.string.doc_page_of, preview.page + 1, preview.pageCount),
                        contentScale = ContentScale.FillWidth,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    if (preview.pageCount > 1) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            IconButton(onClick = { onPage(preview.page - 1) }, enabled = preview.page > 0) {
                                Icon(
                                    Icons.AutoMirrored.Outlined.NavigateBefore,
                                    contentDescription = stringResource(R.string.doc_page_previous),
                                )
                            }
                            Text(stringResource(R.string.doc_page_of, preview.page + 1, preview.pageCount))
                            IconButton(
                                onClick = { onPage(preview.page + 1) },
                                enabled =
                                preview.page < preview.pageCount - 1,
                            ) {
                                Icon(
                                    Icons.AutoMirrored.Outlined.NavigateNext,
                                    contentDescription = stringResource(R.string.doc_page_next),
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Fact(label: String, value: String) {
    Column {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyLarge)
    }
}

@Composable
private fun DocumentEvent.label(): String = when (event) {
    "upload_started" -> stringResource(R.string.event_upload_started)
    "uploaded" -> stringResource(R.string.event_uploaded)
    "upload_rejected" -> stringResource(R.string.event_upload_rejected)
    "upload_cancelled" -> stringResource(R.string.event_upload_cancelled)
    "updated" -> stringResource(R.string.event_updated)
    "member_changed" -> stringResource(R.string.event_member_changed)
    "tags_changed" -> stringResource(R.string.event_tags_changed)
    "deleted" -> stringResource(R.string.event_deleted)
    "restored" -> stringResource(R.string.event_restored)
    "reprocess_requested" -> stringResource(R.string.event_reprocess_requested)
    "processing_started" -> stringResource(R.string.event_processing_started)
    "processing_failed" -> stringResource(R.string.event_processing_failed)
    "processed" -> stringResource(R.string.event_processed)
    else -> stringResource(R.string.event_other, event.replace('_', ' '))
}

@Suppress("LongMethod")
@Composable
private fun EditDialog(
    detail: VaultDocumentDetail,
    members: List<MemberProfile>,
    onSave: (DocumentEdit) -> Unit,
    onDismiss: () -> Unit,
) {
    val document = detail.document
    var title by rememberSaveable { mutableStateOf(document.title) }
    var category by rememberSaveable { mutableStateOf(document.category) }
    var date by rememberSaveable { mutableStateOf(document.documentDate.orEmpty()) }
    var memberId by rememberSaveable { mutableStateOf(document.memberId) }
    var categoryOpen by remember { mutableStateOf(false) }
    val dateValid = date.isBlank() || isIsoDate(date)

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.doc_edit)) },
        text = {
            Column(
                verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm),
                modifier = Modifier.verticalScroll(rememberScrollState()),
            ) {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it.take(120) },
                    label = { Text(stringResource(R.string.doc_edit_title)) },
                    singleLine = true,
                )
                Box {
                    FilterChip(
                        selected = category != null,
                        onClick = { categoryOpen = true },
                        label = { Text(stringResource(category.labelRes())) },
                    )
                    DropdownMenu(expanded = categoryOpen, onDismissRequest = { categoryOpen = false }) {
                        DocumentCategory.entries.forEach { option ->
                            DropdownMenuItem(text = { Text(stringResource(option.labelRes())) }, onClick = {
                                category = option
                                categoryOpen = false
                            })
                        }
                    }
                }
                OutlinedTextField(
                    value = date,
                    onValueChange = { date = it.take(10) },
                    label = { Text(stringResource(R.string.doc_edit_date)) },
                    isError = !dateValid,
                    supportingText = { if (!dateValid) Text(stringResource(R.string.doc_edit_date_invalid)) },
                    singleLine = true,
                )
                if (members.size > 1) {
                    Text(stringResource(R.string.doc_for), style = MaterialTheme.typography.labelMedium)
                    members.forEach { member ->
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier
                                .fillMaxWidth()
                                .selectable(memberId == member.id, role = Role.RadioButton, onClick = {
                                    memberId =
                                        member.id
                                }),
                        ) {
                            RadioButton(selected = memberId == member.id, onClick = null)
                            Text(member.displayName, Modifier.padding(start = MealthTheme.spacing.xs))
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = title.isNotBlank() && dateValid,
                onClick = {
                    onSave(
                        DocumentEdit(
                            title = title.takeIf { it.trim() != document.title },
                            category = category.takeIf { it != document.category },
                            documentDate = date.takeIf { it.isNotBlank() && it != document.documentDate },
                            clearDocumentDate = date.isBlank() && document.documentDate != null,
                            memberId = memberId.takeIf { it != document.memberId },
                        ),
                    )
                },
            ) { Text(stringResource(R.string.doc_save)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.doc_cancel)) } },
    )
}

@Composable
private fun TagsDialog(tags: List<String>, onSave: (List<String>) -> Unit, onDismiss: () -> Unit) {
    var text by rememberSaveable { mutableStateOf(tags.joinToString(", ")) }
    val parsed = parseTags(text)
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.doc_tags)) },
        text = {
            OutlinedTextField(
                value = text,
                onValueChange = { text = it },
                label = { Text(stringResource(R.string.doc_tags_label)) },
                placeholder = { Text(stringResource(R.string.doc_tags_hint)) },
                isError = parsed == null,
                supportingText = { if (parsed == null) Text(stringResource(R.string.doc_tags_invalid)) },
            )
        },
        confirmButton = {
            TextButton(enabled = parsed != null, onClick = {
                parsed?.let(onSave)
            }) { Text(stringResource(R.string.doc_save)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.doc_cancel)) } },
    )
}

private val TAG = Regex("^[a-z0-9][a-z0-9 _-]{0,29}$")
private const val MAX_TAGS = 10

/** Comma-separated tags, normalised like the server does; null when any is invalid. */
fun parseTags(text: String): List<String>? {
    val tags = text.split(',').map { it.trim().lowercase() }.filter { it.isNotEmpty() }.distinct()
    return tags.takeIf { list -> list.size <= MAX_TAGS && list.all { TAG.matches(it) } }
}

fun isIsoDate(text: String): Boolean = try {
    LocalDate.parse(text)
    true
} catch (exception: DateTimeParseException) {
    false
}

/** Medical documents on screen: block screenshots, screen recording and the recents thumbnail. */
@Composable
private fun SecureWindow() {
    val activity = LocalContext.current.findActivity()
    DisposableEffect(activity) {
        activity?.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { activity?.window?.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }
    }
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}
