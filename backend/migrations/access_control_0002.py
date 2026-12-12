"""Database-enforced access control introduced by revision 0002_identity_families.

This module belongs to that revision and must not change once it has been applied
anywhere; later changes go in new revisions. See docs/security/ACCESS_CONTROL.md.

Model
-----
* The API connects as ``mealth_app``: NOSUPERUSER, NOBYPASSRLS and not the owner
  of any table, so row-level security always applies to it.
* Each request transaction sets ``mealth.user_id`` with ``set_config(..., true)``.
  The value is transaction-local, so it never survives on a pooled connection.
* Every family-owned table has a RESTRICTIVE policy that denies all access when the
  context is missing, plus PERMISSIVE policies that grant access by family role.
* Helper functions that need to read membership tables are SECURITY DEFINER with a
  pinned ``search_path``; they are owned by the migration (table-owner) role, which
  is how policies can consult memberships without recursive policy evaluation.
* The audit log is append-only and hash-chained by a trigger.
"""

APP_ROLE = "mealth_app"

UPDATED_AT_TABLES = (
    "users",
    "user_identities",
    "auth_sessions",
    "families",
    "family_memberships",
    "family_members",
    "family_invitations",
)

AUTH_TABLES = (
    "users",
    "user_identities",
    "otp_challenges",
    "auth_rate_events",
    "auth_sessions",
    "refresh_tokens",
    "recovery_codes",
)

FAMILY_TABLES = (
    "families",
    "family_memberships",
    "family_members",
    "caregiver_assignments",
    "family_invitations",
)

_DEFINER = "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public"

HELPER_FUNCTIONS = {
    "mealth_current_user_id()": """
        CREATE FUNCTION mealth_current_user_id() RETURNS uuid
        LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
            SELECT nullif(current_setting('mealth.user_id', true), '')::uuid
        $$""",
    "mealth_family_role(uuid)": f"""
        CREATE FUNCTION mealth_family_role(p_family_id uuid) RETURNS text
        {_DEFINER} AS $$
            SELECT m.role
            FROM family_memberships m
            JOIN families f ON f.id = m.family_id AND f.deleted_at IS NULL
            WHERE m.family_id = p_family_id
              AND m.user_id = mealth_current_user_id()
              AND m.status = 'active'
        $$""",
    "mealth_family_has_members(uuid)": f"""
        CREATE FUNCTION mealth_family_has_members(p_family_id uuid) RETURNS boolean
        {_DEFINER} AS $$
            SELECT EXISTS (
                SELECT 1 FROM family_memberships m
                WHERE m.family_id = p_family_id AND m.status = 'active'
            )
        $$""",
    "mealth_family_bootstrap_allowed(uuid)": f"""
        CREATE FUNCTION mealth_family_bootstrap_allowed(p_family_id uuid) RETURNS boolean
        {_DEFINER} AS $$
            SELECT EXISTS (
                SELECT 1 FROM families f
                WHERE f.id = p_family_id
                  AND f.deleted_at IS NULL
                  AND f.created_by_user_id = mealth_current_user_id()
                  AND NOT EXISTS (
                      SELECT 1 FROM family_memberships m WHERE m.family_id = f.id
                  )
            )
        $$""",
    "mealth_user_identifier_hashes()": f"""
        CREATE FUNCTION mealth_user_identifier_hashes() RETURNS text[]
        {_DEFINER} AS $$
            SELECT coalesce(array_agg(i.lookup_hash), '{{}}'::text[])
            FROM user_identities i
            WHERE i.user_id = mealth_current_user_id()
        $$""",
    "mealth_has_pending_invitation(uuid,text)": f"""
        CREATE FUNCTION mealth_has_pending_invitation(p_family_id uuid, p_role text)
        RETURNS boolean
        {_DEFINER} AS $$
            SELECT EXISTS (
                SELECT 1 FROM family_invitations inv
                WHERE inv.family_id = p_family_id
                  AND inv.role = p_role
                  AND inv.status = 'pending'
                  AND inv.expires_at > now()
                  AND inv.lookup_hash = ANY (mealth_user_identifier_hashes())
            )
        $$""",
    "mealth_is_assigned_caregiver(uuid)": f"""
        CREATE FUNCTION mealth_is_assigned_caregiver(p_member_id uuid) RETURNS boolean
        {_DEFINER} AS $$
            SELECT EXISTS (
                SELECT 1
                FROM caregiver_assignments a
                JOIN family_memberships m ON m.id = a.membership_id
                WHERE a.member_id = p_member_id
                  AND m.user_id = mealth_current_user_id()
                  AND m.status = 'active'
                  AND m.role = 'caregiver'
            )
        $$""",
    "mealth_invitation_allows_assignment(uuid,uuid,uuid)": f"""
        CREATE FUNCTION mealth_invitation_allows_assignment(
            p_family_id uuid, p_membership_id uuid, p_member_id uuid
        ) RETURNS boolean
        {_DEFINER} AS $$
            SELECT EXISTS (
                SELECT 1 FROM family_memberships m
                WHERE m.id = p_membership_id
                  AND m.family_id = p_family_id
                  AND m.user_id = mealth_current_user_id()
                  AND m.status = 'active'
                  AND m.role = 'caregiver'
            ) AND EXISTS (
                SELECT 1 FROM family_invitations inv
                WHERE inv.family_id = p_family_id
                  AND inv.role = 'caregiver'
                  AND inv.status = 'pending'
                  AND inv.expires_at > now()
                  AND inv.lookup_hash = ANY (mealth_user_identifier_hashes())
                  AND p_member_id = ANY (inv.member_ids)
            )
        $$""",
    # Ownership changes are the one membership update that RLS cannot express as a
    # row predicate (two rows change together), so it is a checked definer function.
    "mealth_transfer_family_ownership(uuid,uuid)": """
        CREATE FUNCTION mealth_transfer_family_ownership(p_family_id uuid, p_target_user_id uuid)
        RETURNS void
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            v_caller uuid := mealth_current_user_id();
        BEGIN
            IF v_caller IS NULL THEN
                RAISE EXCEPTION 'access context missing' USING ERRCODE = '42501';
            END IF;
            PERFORM 1 FROM families WHERE id = p_family_id AND deleted_at IS NULL FOR UPDATE;
            IF NOT FOUND OR mealth_family_role(p_family_id) IS DISTINCT FROM 'owner' THEN
                RAISE EXCEPTION 'only the owner can transfer ownership' USING ERRCODE = '42501';
            END IF;
            IF p_target_user_id = v_caller THEN
                RAISE EXCEPTION 'already the owner' USING ERRCODE = '22023';
            END IF;
            PERFORM 1 FROM family_memberships
            WHERE family_id = p_family_id AND user_id = p_target_user_id AND status = 'active'
            FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'target is not an active member' USING ERRCODE = '22023';
            END IF;
            UPDATE family_memberships
            SET role = 'admin', updated_by_user_id = v_caller
            WHERE family_id = p_family_id AND user_id = v_caller AND status = 'active';
            UPDATE family_memberships
            SET role = 'owner', updated_by_user_id = v_caller
            WHERE family_id = p_family_id AND user_id = p_target_user_id AND status = 'active';
            -- Caregiver assignments only apply to the caregiver role.
            DELETE FROM caregiver_assignments a
            USING family_memberships m
            WHERE a.membership_id = m.id
              AND m.family_id = p_family_id AND m.user_id = p_target_user_id;
        END
        $$""",
}

_AUDIT_HASH_SIGNATURE = (
    "mealth_audit_event_hash(bigint,text,timestamp with time zone,uuid,uuid,"
    "text,text,uuid,text,text,text,jsonb)"
)

AUDIT_FUNCTIONS = {
    _AUDIT_HASH_SIGNATURE: """
        CREATE FUNCTION mealth_audit_event_hash(
            p_position bigint, p_prev_hash text, p_occurred_at timestamptz,
            p_actor uuid, p_family uuid, p_action text, p_target_type text,
            p_target_id uuid, p_outcome text, p_request_id text, p_ip_hash text,
            p_details jsonb
        ) RETURNS text
        LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, public AS $$
            SELECT encode(sha256(convert_to(concat_ws(chr(31),
                p_position::text,
                p_prev_hash,
                ((extract(epoch FROM p_occurred_at) * 1000000)::bigint)::text,
                coalesce(p_actor::text, ''),
                coalesce(p_family::text, ''),
                p_action,
                coalesce(p_target_type, ''),
                coalesce(p_target_id::text, ''),
                p_outcome,
                coalesce(p_request_id, ''),
                coalesce(p_ip_hash, ''),
                p_details::text
            ), 'UTF8')), 'hex')
        $$""",
    "mealth_audit_chain()": """
        CREATE FUNCTION mealth_audit_chain() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            v_prev_position bigint;
            v_prev_hash text;
        BEGIN
            -- One writer at a time extends the chain; the lock lasts until commit.
            PERFORM pg_advisory_xact_lock(hashtextextended('mealth_audit_chain', 0));
            SELECT chain_position, hash INTO v_prev_position, v_prev_hash
            FROM audit_events ORDER BY chain_position DESC LIMIT 1;
            NEW.chain_position := coalesce(v_prev_position, 0) + 1;
            NEW.prev_hash := coalesce(v_prev_hash, repeat('0', 64));
            NEW.occurred_at := coalesce(NEW.occurred_at, now());
            NEW.details := coalesce(NEW.details, '{}'::jsonb);
            NEW.hash := mealth_audit_event_hash(
                NEW.chain_position, NEW.prev_hash, NEW.occurred_at, NEW.actor_user_id,
                NEW.family_id, NEW.action, NEW.target_type, NEW.target_id, NEW.outcome,
                NEW.request_id, NEW.ip_hash, NEW.details
            );
            RETURN NEW;
        END
        $$""",
    "mealth_audit_append_only()": """
        CREATE FUNCTION mealth_audit_append_only() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only (% rejected)', TG_OP
                USING ERRCODE = '42501';
        END
        $$""",
    # Returns the chain_position of the first event whose stored hash or link does
    # not match its recomputed value, or NULL when the whole chain verifies.
    "mealth_verify_audit_chain()": """
        CREATE FUNCTION mealth_verify_audit_chain() RETURNS bigint
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            r record;
            v_expected_prev text := repeat('0', 64);
            v_expected_position bigint := 1;
        BEGIN
            FOR r IN SELECT * FROM audit_events ORDER BY chain_position LOOP
                IF r.chain_position <> v_expected_position
                   OR r.prev_hash <> v_expected_prev
                   OR r.hash <> mealth_audit_event_hash(
                        r.chain_position, r.prev_hash, r.occurred_at, r.actor_user_id,
                        r.family_id, r.action, r.target_type, r.target_id, r.outcome,
                        r.request_id, r.ip_hash, r.details) THEN
                    RETURN v_expected_position;
                END IF;
                v_expected_prev := r.hash;
                v_expected_position := v_expected_position + 1;
            END LOOP;
            RETURN NULL;
        END
        $$""",
}

# Functions the application role may call. Everything else is owner-only.
APP_CALLABLE_FUNCTIONS = (
    "mealth_current_user_id()",
    "mealth_family_role(uuid)",
    "mealth_family_has_members(uuid)",
    "mealth_family_bootstrap_allowed(uuid)",
    "mealth_user_identifier_hashes()",
    "mealth_has_pending_invitation(uuid,text)",
    "mealth_is_assigned_caregiver(uuid)",
    "mealth_invitation_allows_assignment(uuid,uuid,uuid)",
    "mealth_transfer_family_ownership(uuid,uuid)",
)

_CTX = "mealth_current_user_id() IS NOT NULL"
_MANAGER = "mealth_family_role(family_id) IN ('owner', 'admin')"

POLICIES = (
    # --- families -------------------------------------------------------------
    f"""CREATE POLICY families_select ON families FOR SELECT TO {APP_ROLE}
        USING (mealth_family_role(id) IS NOT NULL
               OR (created_by_user_id = mealth_current_user_id()
                   AND deleted_at IS NULL
                   AND NOT mealth_family_has_members(id)))""",
    f"""CREATE POLICY families_insert ON families FOR INSERT TO {APP_ROLE}
        WITH CHECK (created_by_user_id = mealth_current_user_id() AND deleted_at IS NULL)""",
    f"""CREATE POLICY families_update ON families FOR UPDATE TO {APP_ROLE}
        USING (mealth_family_role(id) IN ('owner', 'admin'))
        WITH CHECK (mealth_family_role(id) IN ('owner', 'admin'))""",
    # --- family_memberships ----------------------------------------------------
    f"""CREATE POLICY memberships_select ON family_memberships FOR SELECT TO {APP_ROLE}
        USING (mealth_family_role(family_id) IS NOT NULL
               OR user_id = mealth_current_user_id())""",
    f"""CREATE POLICY memberships_insert ON family_memberships FOR INSERT TO {APP_ROLE}
        WITH CHECK (
            user_id = mealth_current_user_id() AND status = 'active' AND (
                (role = 'owner' AND mealth_family_bootstrap_allowed(family_id))
                OR (role <> 'owner' AND mealth_has_pending_invitation(family_id, role))
            ))""",
    f"""CREATE POLICY memberships_update ON family_memberships FOR UPDATE TO {APP_ROLE}
        USING (
            mealth_family_role(family_id) = 'owner'
            OR (mealth_family_role(family_id) = 'admin' AND role IN ('caregiver', 'member'))
            OR user_id = mealth_current_user_id())
        WITH CHECK (
            role <> 'owner' AND (
                mealth_family_role(family_id) = 'owner'
                OR (mealth_family_role(family_id) = 'admin' AND role IN ('caregiver', 'member'))
                OR (user_id = mealth_current_user_id() AND status = 'left')))""",
    # --- family_members --------------------------------------------------------
    f"""CREATE POLICY members_select ON family_members FOR SELECT TO {APP_ROLE}
        USING (mealth_family_role(family_id) IN ('owner', 'admin', 'member')
               OR (mealth_family_role(family_id) = 'caregiver'
                   AND mealth_is_assigned_caregiver(id)))""",
    f"""CREATE POLICY members_insert ON family_members FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_MANAGER})""",
    f"""CREATE POLICY members_update ON family_members FOR UPDATE TO {APP_ROLE}
        USING ({_MANAGER}) WITH CHECK ({_MANAGER})""",
    # --- caregiver_assignments -------------------------------------------------
    f"""CREATE POLICY assignments_select ON caregiver_assignments FOR SELECT TO {APP_ROLE}
        USING (mealth_family_role(family_id) IS NOT NULL)""",
    f"""CREATE POLICY assignments_insert ON caregiver_assignments FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_MANAGER}
                    OR mealth_invitation_allows_assignment(family_id, membership_id, member_id))""",
    f"""CREATE POLICY assignments_delete ON caregiver_assignments FOR DELETE TO {APP_ROLE}
        USING ({_MANAGER})""",
    # --- family_invitations ----------------------------------------------------
    f"""CREATE POLICY invitations_select ON family_invitations FOR SELECT TO {APP_ROLE}
        USING ({_MANAGER} OR lookup_hash = ANY (mealth_user_identifier_hashes()))""",
    f"""CREATE POLICY invitations_insert ON family_invitations FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_MANAGER} AND invited_by_user_id = mealth_current_user_id()
                    AND status = 'pending')""",
    f"""CREATE POLICY invitations_update ON family_invitations FOR UPDATE TO {APP_ROLE}
        USING ({_MANAGER} OR lookup_hash = ANY (mealth_user_identifier_hashes()))
        WITH CHECK ({_MANAGER} OR lookup_hash = ANY (mealth_user_identifier_hashes()))""",
    # --- audit_events ----------------------------------------------------------
    f"""CREATE POLICY audit_select ON audit_events FOR SELECT TO {APP_ROLE}
        USING (actor_user_id = mealth_current_user_id() OR {_MANAGER})""",
    # Failed sign-ins are recorded before any user is known, so inserts need no context.
    f"""CREATE POLICY audit_insert ON audit_events FOR INSERT TO {APP_ROLE}
        WITH CHECK (true)""",
    f"""CREATE POLICY audit_context_required ON audit_events AS RESTRICTIVE
        FOR SELECT TO {APP_ROLE} USING ({_CTX})""",
    *(
        f"""CREATE POLICY {table}_context_required ON {table} AS RESTRICTIVE
            FOR ALL TO {APP_ROLE} USING ({_CTX}) WITH CHECK ({_CTX})"""
        for table in FAMILY_TABLES
    ),
)

GRANTS = (
    f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}",
    *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {APP_ROLE}" for t in AUTH_TABLES),
    f"GRANT SELECT, INSERT, UPDATE, DELETE ON background_jobs TO {APP_ROLE}",
    f"GRANT SELECT, INSERT ON families, family_memberships, family_members, "
    f"family_invitations, caregiver_assignments, audit_events TO {APP_ROLE}",
    # Column-level UPDATE grants: the API cannot rewrite who created what, which
    # family a row belongs to, or what role an invitation grants.
    f"GRANT UPDATE (name, deleted_at, updated_at) ON families TO {APP_ROLE}",
    f"GRANT UPDATE (role, status, ended_at, updated_at, updated_by_user_id) "
    f"ON family_memberships TO {APP_ROLE}",
    f"GRANT UPDATE (display_name, relationship, date_of_birth, linked_user_id, version, "
    f"deleted_at, updated_at, updated_by_user_id) ON family_members TO {APP_ROLE}",
    f"GRANT UPDATE (status, responded_at, accepted_by_user_id, updated_at) "
    f"ON family_invitations TO {APP_ROLE}",
    f"GRANT DELETE ON caregiver_assignments TO {APP_ROLE}",
)


def _upgrade() -> list[str]:
    statements = [
        f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS
                    NOCREATEDB NOCREATEROLE NOREPLICATION;
            END IF;
        END $$""",
    ]
    statements += list(HELPER_FUNCTIONS.values())
    statements += list(AUDIT_FUNCTIONS.values())
    statements += [f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC" for sig in HELPER_FUNCTIONS]
    statements += [f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC" for sig in AUDIT_FUNCTIONS]
    statements += [
        f"GRANT EXECUTE ON FUNCTION {sig} TO {APP_ROLE}" for sig in APP_CALLABLE_FUNCTIONS
    ]
    statements += [
        """CREATE TRIGGER trg_audit_events_chain BEFORE INSERT ON audit_events
           FOR EACH ROW EXECUTE FUNCTION mealth_audit_chain()""",
        """CREATE TRIGGER trg_audit_events_append_only BEFORE UPDATE OR DELETE ON audit_events
           FOR EACH ROW EXECUTE FUNCTION mealth_audit_append_only()""",
        """CREATE TRIGGER trg_audit_events_no_truncate BEFORE TRUNCATE ON audit_events
           FOR EACH STATEMENT EXECUTE FUNCTION mealth_audit_append_only()""",
    ]
    statements += [
        f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY" for t in (*FAMILY_TABLES, "audit_events")
    ]
    statements += list(POLICIES)
    statements += list(GRANTS)
    return statements


def _downgrade() -> list[str]:
    statements = [
        f"REVOKE ALL ON {t} FROM {APP_ROLE}"
        for t in (*AUTH_TABLES, *FAMILY_TABLES, "audit_events", "background_jobs")
    ]
    statements.append(f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}")
    statements += [
        "DROP TRIGGER IF EXISTS trg_audit_events_no_truncate ON audit_events",
        "DROP TRIGGER IF EXISTS trg_audit_events_append_only ON audit_events",
        "DROP TRIGGER IF EXISTS trg_audit_events_chain ON audit_events",
    ]
    # Policies are dropped with their tables; functions must outlive them until then,
    # so drop the policies explicitly first.
    statements += [
        f"DROP POLICY IF EXISTS {policy.split()[2]} ON {policy.split()[4]}" for policy in POLICIES
    ]
    statements += [f"DROP FUNCTION IF EXISTS {sig}" for sig in reversed(AUDIT_FUNCTIONS)]
    statements += [f"DROP FUNCTION IF EXISTS {sig}" for sig in reversed(HELPER_FUNCTIONS)]
    # The role is cluster-wide and may be used by other databases, so it is kept.
    return statements


ACCESS_CONTROL_UPGRADE = _upgrade()
ACCESS_CONTROL_DOWNGRADE = _downgrade()
