package com.mealth.app.feature.vault

import android.content.ActivityNotFoundException
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.core.content.FileProvider
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.ErrorNotice
import com.mealth.app.core.designsystem.component.MealthPrimaryButton
import com.mealth.app.core.designsystem.component.MealthSecondaryButton
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.domain.model.DocumentCategory
import com.mealth.app.domain.model.DocumentSort
import com.mealth.app.domain.model.MemberProfile
import java.io.File
import kotlinx.serialization.Serializable

@Serializable
data object VaultRoute

fun NavGraphBuilder.vaultScreen(onOpenDocument: (familyId: String, documentId: String) -> Unit) {
    composable<VaultRoute> { VaultScreen(onOpenDocument = onOpenDocument) }
}

private val ACCEPTED_TYPES = arrayOf("application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif")

@Composable
fun VaultScreen(
    onOpenDocument: (familyId: String, documentId: String) -> Unit,
    modifier: Modifier = Modifier,
    viewModel: VaultViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    var showAdd by rememberSaveable { mutableStateOf(false) }
    val message = state.message?.resolve()
    LaunchedEffect(message) {
        if (message != null) {
            snackbar.showSnackbar(message)
            viewModel.messageShown()
        }
    }
    val familyId = state.family?.id

    Scaffold(
        modifier = modifier,
        snackbarHost = { SnackbarHost(snackbar) },
        floatingActionButton = {
            if (state.canUpload) {
                ExtendedFloatingActionButton(
                    onClick = { showAdd = true },
                    icon = { Icon(Icons.Outlined.Add, contentDescription = null) },
                    text = { Text(stringResource(R.string.vault_add)) },
                )
            }
        },
    ) { padding ->
        VaultContent(
            state = state,
            padding = padding,
            onRefresh = viewModel::refresh,
            onSelectMember = viewModel::selectMember,
            onSearch = viewModel::search,
            onCategory = viewModel::filterCategory,
            onSort = viewModel::sort,
            onToggleAttention = viewModel::toggleNeedsAttention,
            onClearFilters = viewModel::clearFilters,
            onClearTag = { viewModel.filterTag(null) },
            onLoadMore = viewModel::loadMore,
            onOpen = { documentId -> familyId?.let { onOpenDocument(it, documentId) } },
            onRetryUpload = viewModel::retryUpload,
            onCancelUpload = viewModel::cancelUpload,
            onUploadAnyway = viewModel::uploadAnyway,
        )
    }

    if (showAdd) {
        AddDocumentSheet(
            members = state.members,
            initialMemberId = state.query.memberId ?: state.members.firstOrNull()?.id,
            newCameraFile = viewModel::newCameraFile,
            onFiles = { memberId, category, uris ->
                showAdd = false
                viewModel.upload(memberId, category, uris)
            },
            onPhoto = { memberId, category, file, uri, ok ->
                showAdd = false
                viewModel.photoTaken(memberId, category, file, uri, ok)
            },
            onDismiss = { showAdd = false },
        )
    }
}

@Suppress("LongParameterList", "LongMethod")
@Composable
private fun VaultContent(
    state: VaultUiState,
    padding: PaddingValues,
    onRefresh: () -> Unit,
    onSelectMember: (String?) -> Unit,
    onSearch: (String) -> Unit,
    onCategory: (DocumentCategory?) -> Unit,
    onSort: (DocumentSort) -> Unit,
    onToggleAttention: () -> Unit,
    onClearFilters: () -> Unit,
    onClearTag: () -> Unit,
    onLoadMore: () -> Unit,
    onOpen: (String) -> Unit,
    onRetryUpload: (String) -> Unit,
    onCancelUpload: (String) -> Unit,
    onUploadAnyway: (String) -> Unit,
) {
    val spacing = MealthTheme.spacing
    LazyColumn(
        verticalArrangement = Arrangement.spacedBy(spacing.sm),
        contentPadding = PaddingValues(
            start = spacing.screenGutter,
            end = spacing.screenGutter,
            top = padding.calculateTopPadding() + spacing.lg,
            bottom = padding.calculateBottomPadding() + spacing.xxxl + spacing.lg,
        ),
        modifier = Modifier.fillMaxSize(),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(stringResource(R.string.vault_title), style = MaterialTheme.typography.headlineMedium)
                    state.family?.let {
                        Text(
                            it.name,
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                IconButton(onClick = onRefresh) {
                    Icon(Icons.Outlined.Refresh, contentDescription = stringResource(R.string.vault_refresh))
                }
            }
        }
        if (state.isLoading) {
            item { LinearProgressIndicator(Modifier.fillMaxWidth()) }
            return@LazyColumn
        }
        state.error?.let { error ->
            item { ErrorNotice(error.resolve(), stringResource(R.string.vault_refresh), onRefresh) }
        }
        if (state.isOffline) {
            item { Text(stringResource(R.string.vault_offline), style = MaterialTheme.typography.bodyMedium) }
        }
        if (state.noFamily) {
            item { Text(stringResource(R.string.vault_no_family), style = MaterialTheme.typography.bodyLarge) }
            return@LazyColumn
        }
        if (state.family == null) return@LazyColumn

        item { MemberChips(state.members, state.query.memberId, onSelectMember) }
        item { SearchField(state.query.text, onSearch) }
        item {
            FilterRow(
                state = state,
                onCategory = onCategory,
                onSort = onSort,
                onToggleAttention = onToggleAttention,
                onClearFilters = onClearFilters,
                onClearTag = onClearTag,
            )
        }
        state.overview?.let { overview ->
            item {
                Text(
                    stringResource(
                        R.string.vault_summary,
                        overview.total,
                        overview.processing,
                        overview.needsAttention,
                    ),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        if (!state.canUpload && state.members.isNotEmpty()) {
            item { Text(stringResource(R.string.vault_read_only), style = MaterialTheme.typography.bodySmall) }
        }

        if (state.uploads.isNotEmpty()) {
            item { SectionTitle(stringResource(R.string.vault_uploads_title)) }
            items(state.uploads, key = { "upload-${it.id}" }) { upload ->
                UploadRow(
                    upload = upload,
                    onRetry = { onRetryUpload(upload.id) },
                    onCancel = { onCancelUpload(upload.id) },
                    onUploadAnyway = { onUploadAnyway(upload.id) },
                    onOpenExisting = onOpen,
                )
            }
        }

        val attention = state.overview?.attention.orEmpty()
        if (!state.query.isFiltered && attention.isNotEmpty()) {
            item { SectionTitle(stringResource(R.string.vault_attention_title)) }
            items(attention, key = { "attention-${it.id}" }) { document ->
                DocumentRow(document, state.memberNames[document.memberId], onClick = { onOpen(document.id) })
            }
        }

        item { SectionTitle(stringResource(R.string.vault_recent)) }
        if (state.documents.isEmpty()) {
            item {
                if (state.query.isFiltered) {
                    Text(stringResource(R.string.vault_no_results), style = MaterialTheme.typography.bodyMedium)
                } else {
                    Column(verticalArrangement = Arrangement.spacedBy(spacing.xs)) {
                        Text(stringResource(R.string.vault_empty_title), style = MaterialTheme.typography.titleMedium)
                        Text(stringResource(R.string.vault_empty_body), style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        }
        items(state.documents, key = { it.id }) { document ->
            DocumentRow(document, state.memberNames[document.memberId], onClick = { onOpen(document.id) })
        }
        if (state.nextCursor != null) {
            item {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                    if (state.isLoadingMore) {
                        LinearProgressIndicator(Modifier.fillMaxWidth())
                    } else {
                        TextButton(onClick = onLoadMore) { Text(stringResource(R.string.vault_load_more)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun MemberChips(members: List<MemberProfile>, selected: String?, onSelect: (String?) -> Unit) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs),
        modifier = Modifier.horizontalScroll(rememberScrollState()),
    ) {
        FilterChip(selected = selected == null, onClick = {
            onSelect(null)
        }, label = { Text(stringResource(R.string.vault_everyone)) })
        members.forEach { member ->
            FilterChip(
                selected = selected == member.id,
                onClick = { onSelect(member.id) },
                label = { Text(member.displayName) },
            )
        }
    }
}

@Composable
private fun SearchField(text: String, onSearch: (String) -> Unit) {
    OutlinedTextField(
        value = text,
        onValueChange = onSearch,
        singleLine = true,
        placeholder = { Text(stringResource(R.string.vault_search)) },
        leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null) },
        trailingIcon = {
            if (text.isNotEmpty()) {
                IconButton(onClick = { onSearch("") }) {
                    Icon(Icons.Outlined.Close, contentDescription = stringResource(R.string.vault_clear_search))
                }
            }
        },
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun FilterRow(
    state: VaultUiState,
    onCategory: (DocumentCategory?) -> Unit,
    onSort: (DocumentSort) -> Unit,
    onToggleAttention: () -> Unit,
    onClearFilters: () -> Unit,
    onClearTag: () -> Unit,
) {
    var categoryOpen by remember { mutableStateOf(false) }
    var sortOpen by remember { mutableStateOf(false) }
    val query = state.query
    Row(
        horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs),
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.horizontalScroll(rememberScrollState()),
    ) {
        Box {
            FilterChip(
                selected = query.category != null,
                onClick = { categoryOpen = true },
                label = {
                    Text(
                        query.category?.let { stringResource(it.labelRes()) }
                            ?: stringResource(R.string.vault_filter_category),
                    )
                },
            )
            DropdownMenu(expanded = categoryOpen, onDismissRequest = { categoryOpen = false }) {
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.vault_filter_all_categories)) },
                    onClick = {
                        categoryOpen = false
                        onCategory(null)
                    },
                )
                DocumentCategory.entries.forEach { category ->
                    val count = state.overview?.byCategory?.get(category.wire)
                    DropdownMenuItem(
                        text = { Text(stringResource(category.labelRes()) + (count?.let { " ($it)" } ?: "")) },
                        onClick = {
                            categoryOpen = false
                            onCategory(category)
                        },
                    )
                }
            }
        }
        FilterChip(
            selected = query.needsAttention,
            onClick = onToggleAttention,
            label = { Text(stringResource(R.string.vault_filter_attention)) },
        )
        query.tag?.let { tag ->
            FilterChip(selected = true, onClick = onClearTag, label = {
                Text(stringResource(R.string.vault_tag_filter, tag))
            })
        }
        Box {
            FilterChip(
                selected = false,
                onClick = { sortOpen = true },
                label = { Text(stringResource(R.string.vault_sort) + ": " + stringResource(query.sort.labelRes())) },
            )
            DropdownMenu(expanded = sortOpen, onDismissRequest = { sortOpen = false }) {
                DocumentSort.entries.forEach { sort ->
                    DropdownMenuItem(
                        text = { Text(stringResource(sort.labelRes())) },
                        onClick = {
                            sortOpen = false
                            onSort(sort)
                        },
                    )
                }
            }
        }
        if (query.isFiltered) {
            TextButton(onClick = onClearFilters) { Text(stringResource(R.string.vault_filter_clear)) }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Suppress("LongMethod")
@Composable
private fun AddDocumentSheet(
    members: List<MemberProfile>,
    initialMemberId: String?,
    newCameraFile: () -> File,
    onFiles: (memberId: String, category: DocumentCategory?, uris: List<Uri>) -> Unit,
    onPhoto: (memberId: String, category: DocumentCategory?, file: File, uri: Uri, success: Boolean) -> Unit,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    var memberId by rememberSaveable { mutableStateOf(initialMemberId) }
    var category by rememberSaveable { mutableStateOf<DocumentCategory?>(null) }
    var categoryOpen by remember { mutableStateOf(false) }
    var cameraError by remember { mutableStateOf(false) }
    var pendingPhoto by remember { mutableStateOf<Pair<File, Uri>?>(null) }

    val pickFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        val member = memberId
        if (member != null && uris.isNotEmpty()) onFiles(member, category, uris)
    }
    val takePhoto = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        val member = memberId
        val photo = pendingPhoto
        pendingPhoto = null
        if (member != null && photo != null) onPhoto(member, category, photo.first, photo.second, ok)
    }

    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier
                .padding(horizontal = MealthTheme.spacing.screenGutter)
                .padding(bottom = MealthTheme.spacing.lg)
                .navigationBarsPadding(),
        ) {
            Text(stringResource(R.string.vault_add_title), style = MaterialTheme.typography.titleLarge)
            Text(stringResource(R.string.vault_add_for), style = MaterialTheme.typography.titleSmall)
            members.forEach { member ->
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .selectable(selected = memberId == member.id, role = Role.RadioButton, onClick = {
                            memberId =
                                member.id
                        }),
                ) {
                    RadioButton(selected = memberId == member.id, onClick = null)
                    Text(member.displayName, modifier = Modifier.padding(start = MealthTheme.spacing.xs))
                }
            }
            Text(stringResource(R.string.vault_add_category), style = MaterialTheme.typography.titleSmall)
            Box {
                FilterChip(
                    selected = category != null,
                    onClick = { categoryOpen = true },
                    label = {
                        Text(
                            category?.let { stringResource(it.labelRes()) }
                                ?: stringResource(R.string.vault_add_category_auto),
                        )
                    },
                )
                DropdownMenu(expanded = categoryOpen, onDismissRequest = { categoryOpen = false }) {
                    DropdownMenuItem(
                        text = { Text(stringResource(R.string.vault_add_category_auto)) },
                        onClick = {
                            category = null
                            categoryOpen = false
                        },
                    )
                    DocumentCategory.entries.forEach { option ->
                        DropdownMenuItem(
                            text = { Text(stringResource(option.labelRes())) },
                            onClick = {
                                category = option
                                categoryOpen = false
                            },
                        )
                    }
                }
            }
            Text(stringResource(R.string.vault_add_hint), style = MaterialTheme.typography.bodySmall)
            if (cameraError) {
                Text(
                    stringResource(R.string.vault_camera_unavailable),
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            MealthPrimaryButton(
                text = stringResource(R.string.vault_add_files),
                onClick = { pickFiles.launch(ACCEPTED_TYPES) },
                enabled = memberId != null,
                modifier = Modifier.fillMaxWidth(),
            )
            MealthSecondaryButton(
                text = stringResource(R.string.vault_add_camera),
                onClick = {
                    val file = newCameraFile()
                    val uri = FileProvider.getUriForFile(context, "${context.packageName}.vaultfiles", file)
                    pendingPhoto = file to uri
                    try {
                        takePhoto.launch(uri)
                    } catch (exception: ActivityNotFoundException) {
                        pendingPhoto = null
                        file.delete()
                        cameraError = true
                    }
                },
                enabled = memberId != null,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}
