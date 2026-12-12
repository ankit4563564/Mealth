package com.mealth.app.feature.family

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.ExpandMore
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import com.mealth.app.R
import com.mealth.app.core.designsystem.component.MealthPrimaryButton
import com.mealth.app.core.designsystem.component.MealthSecondaryButton
import com.mealth.app.core.designsystem.component.StatusLine
import com.mealth.app.core.designsystem.component.StatusTone
import com.mealth.app.core.designsystem.theme.MealthTheme
import com.mealth.app.domain.model.FamilyAccessEntry
import com.mealth.app.domain.model.FamilyRole
import com.mealth.app.domain.model.FamilySummary
import com.mealth.app.domain.model.Invitation
import com.mealth.app.domain.model.MemberProfile
import kotlinx.serialization.Serializable

@Serializable
data object FamilyRoute

fun NavGraphBuilder.familyScreen(onOpenAccount: () -> Unit) {
    composable<FamilyRoute> {
        val viewModel: FamilyViewModel = hiltViewModel()
        val uiState by viewModel.uiState.collectAsStateWithLifecycle()
        FamilyScreen(uiState = uiState, actions = FamilyActions.from(viewModel, onOpenAccount))
    }
}

/** Every user action on the Family screen, so the screen stays a pure function of state. */
data class FamilyActions(
    val onOpenAccount: () -> Unit = {},
    val onRetry: () -> Unit = {},
    val onSwitch: (String) -> Unit = {},
    val onCreate: (String) -> Unit = {},
    val onAccept: (Invitation) -> Unit = {},
    val onDecline: (Invitation) -> Unit = {},
    val onAddProfile: (String, String?) -> Unit = { _, _ -> },
    val onInvite: (String, FamilyRole, List<String>) -> Unit = { _, _, _ -> },
    val onCancelInvitation: (Invitation) -> Unit = {},
    val onChangeRole: (FamilyAccessEntry, FamilyRole) -> Unit = { _, _ -> },
    val onAssign: (FamilyAccessEntry, List<String>) -> Unit = { _, _ -> },
    val onRevoke: (FamilyAccessEntry) -> Unit = {},
    val onMakeOwner: (FamilyAccessEntry) -> Unit = {},
    val onLeave: () -> Unit = {},
    val onDismissMessage: () -> Unit = {},
) {
    companion object {
        fun from(vm: FamilyViewModel, onOpenAccount: () -> Unit) = FamilyActions(
            onOpenAccount = onOpenAccount,
            onRetry = { vm.refresh() },
            onSwitch = vm::switchTo,
            onCreate = vm::createFamily,
            onAccept = vm::accept,
            onDecline = vm::decline,
            onAddProfile = vm::addProfile,
            onInvite = vm::invite,
            onCancelInvitation = vm::cancelInvitation,
            onChangeRole = vm::changeRole,
            onAssign = vm::assign,
            onRevoke = vm::revoke,
            onMakeOwner = vm::makeOwner,
            onLeave = vm::leave,
            onDismissMessage = vm::dismissMessage,
        )
    }
}

@Composable
fun FamilyScreen(uiState: FamilyUiState, actions: FamilyActions, modifier: Modifier = Modifier) {
    var showSwitcher by rememberSaveable { mutableStateOf(false) }
    var showInvite by rememberSaveable { mutableStateOf(false) }
    var showAddProfile by rememberSaveable { mutableStateOf(false) }
    var managing by remember { mutableStateOf<FamilyAccessEntry?>(null) }

    Column(
        verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.lg),
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = MealthTheme.spacing.screenGutter, vertical = MealthTheme.spacing.lg)
            .widthIn(max = MealthTheme.sizing.readingWidth),
    ) {
        FamilyHeader(
            name = uiState.active?.detail?.name,
            role = uiState.active?.detail?.role,
            canSwitch = uiState.families.isNotEmpty(),
            onSwitch = { showSwitcher = true },
            onOpenAccount = actions.onOpenAccount,
        )
        if (uiState.isLoading || uiState.isWorking) {
            LinearProgressIndicator(Modifier.fillMaxWidth())
        }
        if (uiState.isOffline) StatusLine(stringResource(R.string.family_offline), StatusTone.Pending)
        uiState.error?.let { StatusLine(it.resolve(), StatusTone.Attention) }
        uiState.message?.let { StatusLine(it.resolve(), StatusTone.Positive) }

        uiState.pendingInvitations.forEach { invitation ->
            PendingInvitationCard(invitation, onAccept = {
                actions.onAccept(invitation)
            }, onDecline = { actions.onDecline(invitation) })
        }

        if (uiState.hasNoFamily) {
            CreateFamilyCard(onCreate = actions.onCreate, enabled = !uiState.isWorking && !uiState.isOffline)
        }

        val active = uiState.active
        if (active != null) {
            Section(title = stringResource(R.string.family_profiles)) {
                if (active.profiles.isEmpty()) {
                    Text(
                        stringResource(R.string.family_profiles_empty),
                        style = MaterialTheme.typography.bodyLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                active.profiles.forEach { ProfileRow(it) }
                if (active.canManageProfiles) {
                    MealthSecondaryButton(stringResource(R.string.family_add_profile), onClick = {
                        showAddProfile = true
                    })
                }
            }
            Section(title = stringResource(R.string.family_people)) {
                active.people.forEach { entry ->
                    PersonRow(
                        entry = entry,
                        profiles = active.profiles,
                        onClick = if (active.canManage(entry)) ({ managing = entry }) else null,
                    )
                }
                if (active.canInvite) {
                    MealthPrimaryButton(
                        text = stringResource(R.string.family_invite),
                        onClick = { showInvite = true },
                        enabled = !uiState.isOffline,
                        modifier = Modifier.fillMaxWidth().testTag("invite"),
                    )
                }
            }
            if (active.sentInvitations.isNotEmpty()) {
                Section(title = stringResource(R.string.family_invitations_sent)) {
                    active.sentInvitations.forEach { invitation ->
                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                            Column(Modifier.weight(1f)) {
                                Text(invitation.addressee, style = MaterialTheme.typography.bodyLarge)
                                Text(
                                    roleLabel(invitation.role),
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            TextButton(onClick = { actions.onCancelInvitation(invitation) }) {
                                Text(stringResource(R.string.family_invitation_cancel))
                            }
                        }
                    }
                }
            }
            if (active.detail.role != FamilyRole.OWNER) {
                TextButton(onClick = actions.onLeave) {
                    Text(stringResource(R.string.family_leave), color = MaterialTheme.colorScheme.error)
                }
            }
        }
    }

    if (showSwitcher) {
        FamilySwitcherSheet(
            families = uiState.families,
            activeId = uiState.active?.detail?.id,
            onSelect = {
                showSwitcher = false
                actions.onSwitch(it)
            },
            onCreate = {
                showSwitcher = false
                actions.onCreate(it)
            },
            onDismiss = { showSwitcher = false },
        )
    }
    val active = uiState.active
    if (showInvite && active != null) {
        InviteSheet(
            familyName = active.detail.name,
            roles = FamilyRole.assignableBy(active.detail.role),
            profiles = active.profiles,
            onSend = { identifier, role, members ->
                showInvite = false
                actions.onInvite(identifier, role, members)
            },
            onDismiss = { showInvite = false },
        )
    }
    if (showAddProfile) {
        AddProfileDialog(
            onAdd = { name, relationship ->
                showAddProfile = false
                actions.onAddProfile(name, relationship)
            },
            onDismiss = { showAddProfile = false },
        )
    }
    val entry = managing
    if (entry != null && active != null) {
        AccessSheet(
            entry = entry,
            roles = FamilyRole.assignableBy(active.detail.role),
            profiles = active.profiles,
            canTransfer = active.canTransfer,
            onChangeRole = { actions.onChangeRole(entry, it) },
            onAssign = { actions.onAssign(entry, it) },
            onRevoke = { actions.onRevoke(entry) },
            onMakeOwner = { actions.onMakeOwner(entry) },
            onDismiss = { managing = null },
        )
    }
}

@Composable
private fun FamilyHeader(
    name: String?,
    role: FamilyRole?,
    canSwitch: Boolean,
    onSwitch: () -> Unit,
    onOpenAccount: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(R.string.family_eyebrow),
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.weight(1f),
            )
            IconButton(onClick = onOpenAccount, modifier = Modifier.testTag("account")) {
                Icon(Icons.Outlined.AccountCircle, contentDescription = stringResource(R.string.account_open))
            }
        }
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier
                .heightIn(min = MealthTheme.sizing.minTouchTarget)
                .clickable(
                    enabled = canSwitch,
                    role = Role.Button,
                    onClickLabel = stringResource(R.string.family_switch),
                    onClick = onSwitch,
                ),
        ) {
            Text(
                text = name ?: stringResource(R.string.family_title),
                style = MaterialTheme.typography.headlineLarge,
                modifier = Modifier.semantics { heading() },
            )
            if (canSwitch) Icon(Icons.Outlined.ExpandMore, contentDescription = null)
        }
        if (role != null) {
            Text(
                stringResource(R.string.family_your_role, roleLabel(role).lowercase()),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun Section(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm)) {
        Text(title, style = MaterialTheme.typography.titleLarge, modifier = Modifier.semantics { heading() })
        Surface(
            shape = MaterialTheme.shapes.large,
            color = MaterialTheme.colorScheme.surfaceContainer,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
                modifier = Modifier.padding(MealthTheme.spacing.lg),
                content = content,
            )
        }
    }
}

@Composable
private fun Initial(name: String) {
    Box(
        contentAlignment = Alignment.Center,
        modifier = Modifier
            .size(44.dp)
            .background(MaterialTheme.colorScheme.primaryContainer, CircleShape),
    ) {
        Text(
            name.trim().firstOrNull()?.uppercase() ?: "•",
            style = MaterialTheme.typography.titleMedium,
            color = MaterialTheme.colorScheme.onPrimaryContainer,
        )
    }
}

@Composable
private fun ProfileRow(profile: MemberProfile) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Initial(profile.displayName)
        Column {
            Text(profile.displayName, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
            profile.relationship?.let {
                Text(
                    it,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun PersonRow(entry: FamilyAccessEntry, profiles: List<MemberProfile>, onClick: (() -> Unit)?) {
    val name = entry.displayName ?: stringResource(R.string.access_someone)
    val assigned = profiles.filter { it.id in entry.assignedMemberIds }.joinToString { it.displayName }
    Row(
        horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = MealthTheme.sizing.minTouchTarget)
            .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier),
    ) {
        Initial(name)
        Column(Modifier.weight(1f)) {
            Text(
                if (entry.isYou) "$name · ${stringResource(R.string.family_you)}" else name,
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.Medium,
            )
            val detail = if (entry.role == FamilyRole.CAREGIVER &&
                assigned.isNotEmpty()
            ) {
                "${roleLabel(entry.role)} · $assigned"
            } else {
                roleLabel(entry.role)
            }
            Text(
                detail,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (onClick != null) Icon(Icons.Outlined.ExpandMore, contentDescription = null)
    }
}

@Composable
private fun PendingInvitationCard(invitation: Invitation, onAccept: () -> Unit, onDecline: () -> Unit) {
    Surface(
        shape = MaterialTheme.shapes.large,
        color = MaterialTheme.colorScheme.tertiaryContainer,
        contentColor = MaterialTheme.colorScheme.onTertiaryContainer,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier.padding(MealthTheme.spacing.lg),
        ) {
            Text(
                stringResource(
                    R.string.family_pending_invite,
                    invitation.inviterName,
                    invitation.familyName,
                    roleLabel(invitation.role).lowercase(),
                ),
                style = MaterialTheme.typography.bodyLarge,
            )
            Text(roleDescription(invitation.role), style = MaterialTheme.typography.bodyMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm)) {
                MealthPrimaryButton(stringResource(R.string.family_accept), onClick = onAccept)
                MealthSecondaryButton(stringResource(R.string.family_decline), onClick = onDecline)
            }
        }
    }
}

@Composable
private fun CreateFamilyCard(onCreate: (String) -> Unit, enabled: Boolean) {
    var name by rememberSaveable { mutableStateOf("") }
    Column(verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md)) {
        Text(stringResource(R.string.family_create_title), style = MaterialTheme.typography.headlineSmall)
        Text(
            stringResource(R.string.family_create_body),
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        OutlinedTextField(
            value = name,
            onValueChange = { name = it.take(80) },
            label = { Text(stringResource(R.string.family_name_label)) },
            singleLine = true,
            shape = MaterialTheme.shapes.medium,
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words),
            modifier = Modifier.fillMaxWidth().testTag("family-name"),
        )
        MealthPrimaryButton(
            text = stringResource(R.string.family_create),
            onClick = { onCreate(name) },
            enabled = enabled && name.isNotBlank(),
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FamilySwitcherSheet(
    families: List<FamilySummary>,
    activeId: String?,
    onSelect: (String) -> Unit,
    onCreate: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    var newName by rememberSaveable { mutableStateOf("") }
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm),
            modifier = Modifier
                .padding(horizontal = MealthTheme.spacing.screenGutter)
                .navigationBarsPadding()
                .padding(bottom = MealthTheme.spacing.lg),
        ) {
            Text(stringResource(R.string.family_switch), style = MaterialTheme.typography.titleLarge)
            families.forEach { family ->
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(min = MealthTheme.sizing.minTouchTarget)
                        .selectable(selected = family.id == activeId, role = Role.RadioButton, onClick = {
                            onSelect(family.id)
                        }),
                ) {
                    RadioButton(selected = family.id == activeId, onClick = null)
                    Spacer(Modifier.size(MealthTheme.spacing.sm))
                    Column {
                        Text(family.name, style = MaterialTheme.typography.bodyLarge)
                        Text(
                            roleLabel(family.role),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
            Spacer(Modifier.height(MealthTheme.spacing.sm))
            OutlinedTextField(
                value = newName,
                onValueChange = { newName = it.take(80) },
                label = { Text(stringResource(R.string.family_name_label)) },
                singleLine = true,
                shape = MaterialTheme.shapes.medium,
                modifier = Modifier.fillMaxWidth(),
            )
            MealthSecondaryButton(
                text = stringResource(R.string.family_create_another),
                onClick = { onCreate(newName) },
                enabled = newName.isNotBlank(),
            )
        }
    }
}

@Composable
private fun RoleOptions(roles: List<FamilyRole>, selected: FamilyRole?, onSelect: (FamilyRole) -> Unit) {
    roles.forEach { role ->
        Row(
            verticalAlignment = Alignment.Top,
            modifier = Modifier
                .fillMaxWidth()
                .selectable(selected = role == selected, role = Role.RadioButton, onClick = { onSelect(role) })
                .padding(vertical = MealthTheme.spacing.xs),
        ) {
            RadioButton(selected = role == selected, onClick = null)
            Spacer(Modifier.size(MealthTheme.spacing.sm))
            Column {
                Text(roleLabel(role), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                Text(
                    roleDescription(role),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun ProfileChecklist(profiles: List<MemberProfile>, selected: List<String>, onToggle: (String) -> Unit) {
    profiles.forEach { profile ->
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = MealthTheme.sizing.minTouchTarget)
                .toggleable(value = profile.id in selected, role = Role.Checkbox, onValueChange = {
                    onToggle(profile.id)
                }),
        ) {
            Checkbox(checked = profile.id in selected, onCheckedChange = null)
            Spacer(Modifier.size(MealthTheme.spacing.sm))
            Text(profile.displayName, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun InviteSheet(
    familyName: String,
    roles: List<FamilyRole>,
    profiles: List<MemberProfile>,
    onSend: (String, FamilyRole, List<String>) -> Unit,
    onDismiss: () -> Unit,
) {
    var identifier by rememberSaveable { mutableStateOf("") }
    var role by remember { mutableStateOf(roles.lastOrNull()) }
    val assigned = remember { mutableStateListOf<String>() }
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier
                .verticalScroll(rememberScrollState())
                .padding(horizontal = MealthTheme.spacing.screenGutter)
                .navigationBarsPadding()
                .padding(bottom = MealthTheme.spacing.lg),
        ) {
            Text(stringResource(R.string.invite_title, familyName), style = MaterialTheme.typography.titleLarge)
            OutlinedTextField(
                value = identifier,
                onValueChange = { identifier = it.take(254) },
                label = { Text(stringResource(R.string.invite_identifier)) },
                singleLine = true,
                shape = MaterialTheme.shapes.medium,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
                modifier = Modifier.fillMaxWidth().testTag("invite-identifier"),
            )
            Text(stringResource(R.string.invite_role), style = MaterialTheme.typography.titleMedium)
            RoleOptions(roles, role) { role = it }
            if (role == FamilyRole.CAREGIVER && profiles.isNotEmpty()) {
                Text(stringResource(R.string.invite_assign), style = MaterialTheme.typography.titleMedium)
                ProfileChecklist(profiles, assigned) { id ->
                    if (id in
                        assigned
                    ) {
                        assigned.remove(id)
                    } else {
                        assigned.add(id)
                    }
                }
            }
            MealthPrimaryButton(
                text = stringResource(R.string.invite_send),
                onClick = {
                    val chosen = role ?: return@MealthPrimaryButton
                    onSend(identifier, chosen, if (chosen == FamilyRole.CAREGIVER) assigned.toList() else emptyList())
                },
                enabled = identifier.isNotBlank() && role != null,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AccessSheet(
    entry: FamilyAccessEntry,
    roles: List<FamilyRole>,
    profiles: List<MemberProfile>,
    canTransfer: Boolean,
    onChangeRole: (FamilyRole) -> Unit,
    onAssign: (List<String>) -> Unit,
    onRevoke: () -> Unit,
    onMakeOwner: () -> Unit,
    onDismiss: () -> Unit,
) {
    val name = entry.displayName ?: stringResource(R.string.access_someone)
    var role by remember(entry) { mutableStateOf(entry.role) }
    val assigned = remember(entry) { mutableStateListOf<String>().apply { addAll(entry.assignedMemberIds) } }
    var confirm by remember { mutableStateOf<ConfirmAction?>(null) }
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.md),
            modifier = Modifier
                .verticalScroll(rememberScrollState())
                .padding(horizontal = MealthTheme.spacing.screenGutter)
                .navigationBarsPadding()
                .padding(bottom = MealthTheme.spacing.lg),
        ) {
            Text(stringResource(R.string.access_title, name), style = MaterialTheme.typography.titleLarge)
            Text(stringResource(R.string.access_role), style = MaterialTheme.typography.titleMedium)
            RoleOptions(roles, role) { role = it }
            if (role == FamilyRole.CAREGIVER && profiles.isNotEmpty()) {
                Text(stringResource(R.string.access_assignments), style = MaterialTheme.typography.titleMedium)
                ProfileChecklist(profiles, assigned) { id ->
                    if (id in
                        assigned
                    ) {
                        assigned.remove(id)
                    } else {
                        assigned.add(id)
                    }
                }
            }
            MealthPrimaryButton(
                text = stringResource(R.string.family_save),
                onClick = {
                    if (role != entry.role) onChangeRole(role)
                    if (role == FamilyRole.CAREGIVER &&
                        assigned.toSet() != entry.assignedMemberIds.toSet()
                    ) {
                        onAssign(assigned.toList())
                    }
                    onDismiss()
                },
                modifier = Modifier.fillMaxWidth(),
            )
            if (canTransfer) {
                MealthSecondaryButton(stringResource(R.string.access_transfer), onClick = {
                    confirm =
                        ConfirmAction.Transfer
                })
            }
            TextButton(onClick = { confirm = ConfirmAction.Revoke }) {
                Text(stringResource(R.string.access_remove), color = MaterialTheme.colorScheme.error)
            }
        }
    }
    confirm?.let { action ->
        AlertDialog(
            onDismissRequest = { confirm = null },
            text = {
                Text(
                    stringResource(
                        if (action ==
                            ConfirmAction.Revoke
                        ) {
                            R.string.access_remove_confirm
                        } else {
                            R.string.access_transfer_confirm
                        },
                        name,
                    ),
                    style = MaterialTheme.typography.bodyLarge,
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirm = null
                    if (action == ConfirmAction.Revoke) onRevoke() else onMakeOwner()
                    onDismiss()
                }) {
                    Text(
                        stringResource(
                            if (action ==
                                ConfirmAction.Revoke
                            ) {
                                R.string.access_remove
                            } else {
                                R.string.access_transfer
                            },
                        ),
                    )
                }
            },
            dismissButton = {
                TextButton(onClick = { confirm = null }) { Text(stringResource(R.string.family_cancel)) }
            },
        )
    }
}

private enum class ConfirmAction { Revoke, Transfer }

@Composable
private fun AddProfileDialog(onAdd: (String, String?) -> Unit, onDismiss: () -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    var relationship by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.family_add_profile)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(MealthTheme.spacing.sm)) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it.take(80) },
                    label = { Text(stringResource(R.string.family_profile_name)) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words),
                )
                OutlinedTextField(
                    value = relationship,
                    onValueChange = { relationship = it.take(40) },
                    label = { Text(stringResource(R.string.family_profile_relationship)) },
                    singleLine = true,
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onAdd(name, relationship.ifBlank { null }) }, enabled = name.isNotBlank()) {
                Text(stringResource(R.string.family_save))
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.family_cancel)) } },
    )
}

@Composable
fun roleLabel(role: FamilyRole): String = stringResource(
    when (role) {
        FamilyRole.OWNER -> R.string.role_owner
        FamilyRole.ADMIN -> R.string.role_admin
        FamilyRole.CAREGIVER -> R.string.role_caregiver
        FamilyRole.MEMBER -> R.string.role_member
    },
)

@Composable
fun roleDescription(role: FamilyRole): String = stringResource(
    when (role) {
        FamilyRole.OWNER -> R.string.role_owner_desc
        FamilyRole.ADMIN -> R.string.role_admin_desc
        FamilyRole.CAREGIVER -> R.string.role_caregiver_desc
        FamilyRole.MEMBER -> R.string.role_member_desc
    },
)
