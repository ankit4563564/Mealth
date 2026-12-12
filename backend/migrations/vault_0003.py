"""Row-level security, grants and helper functions for the Medical Vault (migration 0003).

Two database roles touch vault tables:

* ``mealth_app`` (the API) acts for a signed-in user (``mealth.user_id``). It sees a
  document only if the user may see the family member the document belongs to: owners,
  administrators and members see every member; caregivers only their assigned members.
* ``mealth_worker`` (background processing) acts for one family per transaction
  (``mealth.job_family_id``), never for a user, and has no access to identity or family
  tables beyond what cleanup jobs need.

Both are NOSUPERUSER NOBYPASSRLS and own no tables. Restrictive policies require the
matching context, so a session without it sees nothing.
"""

APP_ROLE = "mealth_app"
WORKER_ROLE = "mealth_worker"

VAULT_TABLES = (
    "medical_documents",
    "document_versions",
    "document_tags",
    "document_events",
    "document_pages",
    "extraction_runs",
    "document_classifications",
    "extracted_items",
    "extracted_fields",
    "extraction_corrections",
    "confirmed_facts",
    "vault_domain_events",
)
UPDATED_AT_TABLES = (
    "medical_documents",
    "document_versions",
    "document_pages",
    "extraction_runs",
    "extracted_items",
    "extracted_fields",
    "confirmed_facts",
)

_DEFINER = "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public"

HELPER_FUNCTIONS = {
    "mealth_job_family_id()": """
        CREATE FUNCTION mealth_job_family_id() RETURNS uuid
        LANGUAGE sql STABLE SET search_path = pg_catalog, public AS $$
            SELECT nullif(current_setting('mealth.job_family_id', true), '')::uuid
        $$""",
    # May the signed-in user see records of this family member?
    "mealth_can_access_member(uuid,uuid)": f"""
        CREATE FUNCTION mealth_can_access_member(p_family_id uuid, p_member_id uuid)
        RETURNS boolean
        {_DEFINER} AS $$
            SELECT EXISTS (
                SELECT 1 FROM family_members fm
                WHERE fm.id = p_member_id AND fm.family_id = p_family_id
                  AND fm.deleted_at IS NULL
            ) AND (
                mealth_family_role(p_family_id) IN ('owner', 'admin', 'member')
                OR (mealth_family_role(p_family_id) = 'caregiver'
                    AND mealth_is_assigned_caregiver(p_member_id))
            )
        $$""",
    # Child rows: the document must be in the same family and visible to the user.
    "mealth_can_access_document(uuid,uuid)": f"""
        CREATE FUNCTION mealth_can_access_document(p_document_id uuid, p_family_id uuid)
        RETURNS boolean
        {_DEFINER} AS $$
            SELECT coalesce((
                SELECT mealth_can_access_member(d.family_id, d.member_id)
                FROM medical_documents d
                WHERE d.id = p_document_id AND d.family_id = p_family_id
            ), false)
        $$""",
}

_CTX = "mealth_current_user_id() IS NOT NULL"
_JOB_CTX = "mealth_job_family_id() IS NOT NULL"
_ME = "mealth_current_user_id()"


def _doc(column: str = "document_id") -> str:
    return f"mealth_can_access_document({column}, family_id)"


POLICIES = (
    # --- medical_documents ----------------------------------------------------------
    f"""CREATE POLICY medical_documents_select ON medical_documents FOR SELECT TO {APP_ROLE}
        USING (mealth_can_access_member(family_id, member_id))""",
    f"""CREATE POLICY medical_documents_insert ON medical_documents FOR INSERT TO {APP_ROLE}
        WITH CHECK (mealth_can_access_member(family_id, member_id)
                    AND uploaded_by_user_id = {_ME})""",
    f"""CREATE POLICY medical_documents_update ON medical_documents FOR UPDATE TO {APP_ROLE}
        USING (mealth_can_access_member(family_id, member_id))
        WITH CHECK (mealth_can_access_member(family_id, member_id))""",
    # --- document_versions ----------------------------------------------------------
    f"""CREATE POLICY document_versions_select ON document_versions FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY document_versions_insert ON document_versions FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_doc()} AND created_by_user_id = {_ME})""",
    f"""CREATE POLICY document_versions_update ON document_versions FOR UPDATE TO {APP_ROLE}
        USING ({_doc()}) WITH CHECK ({_doc()})""",
    # --- tags and history -------------------------------------------------------------
    f"""CREATE POLICY document_tags_select ON document_tags FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY document_tags_insert ON document_tags FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_doc()})""",
    f"""CREATE POLICY document_tags_delete ON document_tags FOR DELETE TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY document_events_select ON document_events FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY document_events_insert ON document_events FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_doc()} AND actor_user_id = {_ME})""",
    # --- source and interpreted layers (written by the worker) ------------------------
    f"""CREATE POLICY document_pages_select ON document_pages FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY extraction_runs_select ON extraction_runs FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY document_classifications_select ON document_classifications
        FOR SELECT TO {APP_ROLE} USING ({_doc()})""",
    f"""CREATE POLICY document_classifications_insert ON document_classifications
        FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_doc()} AND source = 'user' AND created_by_user_id = {_ME})""",
    f"""CREATE POLICY extracted_items_select ON extracted_items FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY extracted_items_update ON extracted_items FOR UPDATE TO {APP_ROLE}
        USING ({_doc()}) WITH CHECK ({_doc()})""",
    f"""CREATE POLICY extracted_fields_select ON extracted_fields FOR SELECT TO {APP_ROLE}
        USING ({_doc()})""",
    f"""CREATE POLICY extracted_fields_update ON extracted_fields FOR UPDATE TO {APP_ROLE}
        USING ({_doc()}) WITH CHECK ({_doc()} AND reviewed_by_user_id = {_ME})""",
    f"""CREATE POLICY extraction_corrections_select ON extraction_corrections
        FOR SELECT TO {APP_ROLE} USING ({_doc()})""",
    f"""CREATE POLICY extraction_corrections_insert ON extraction_corrections
        FOR INSERT TO {APP_ROLE} WITH CHECK ({_doc()} AND user_id = {_ME})""",
    # --- confirmed layer --------------------------------------------------------------
    f"""CREATE POLICY confirmed_facts_select ON confirmed_facts FOR SELECT TO {APP_ROLE}
        USING (mealth_can_access_member(family_id, member_id))""",
    f"""CREATE POLICY confirmed_facts_insert ON confirmed_facts FOR INSERT TO {APP_ROLE}
        WITH CHECK ({_doc()} AND mealth_can_access_member(family_id, member_id)
                    AND confirmed_by_user_id = {_ME})""",
    f"""CREATE POLICY confirmed_facts_update ON confirmed_facts FOR UPDATE TO {APP_ROLE}
        USING (mealth_can_access_member(family_id, member_id))
        WITH CHECK (mealth_can_access_member(family_id, member_id))""",
    f"""CREATE POLICY vault_domain_events_select ON vault_domain_events
        FOR SELECT TO {APP_ROLE} USING (mealth_family_role(family_id) IS NOT NULL)""",
    f"""CREATE POLICY vault_domain_events_insert ON vault_domain_events
        FOR INSERT TO {APP_ROLE} WITH CHECK (mealth_family_role(family_id) IS NOT NULL)""",
    # --- context requirements -------------------------------------------------------
    *(
        f"""CREATE POLICY {t}_app_context ON {t} AS RESTRICTIVE FOR ALL TO {APP_ROLE}
            USING ({_CTX}) WITH CHECK ({_CTX})"""
        for t in VAULT_TABLES
    ),
    # --- worker: one family per transaction -----------------------------------------
    *(
        f"""CREATE POLICY {t}_worker ON {t} FOR ALL TO {WORKER_ROLE}
            USING (family_id = mealth_job_family_id())
            WITH CHECK (family_id = mealth_job_family_id())"""
        for t in VAULT_TABLES
    ),
    *(
        f"""CREATE POLICY {t}_worker_context ON {t} AS RESTRICTIVE FOR ALL TO {WORKER_ROLE}
            USING ({_JOB_CTX}) WITH CHECK ({_JOB_CTX})"""
        for t in VAULT_TABLES
    ),
)

_APP_UPDATE_COLUMNS = {
    "medical_documents": (
        "title, category, category_source, document_date, member_id, status, "
        "processing_stage, failure_code, current_version_id, version, deleted_at, "
        "purge_after, updated_at"
    ),
    "document_versions": "upload_status, multipart_upload_id, part_size, uploaded_at, updated_at",
    "extracted_items": "review_status, confirmed_fact_id, updated_at",
    # extracted_value / extracted_normalized / confidence / evidence are not here: the
    # original extraction can never be overwritten by the API.
    "extracted_fields": (
        "status, current_value, current_normalized, reviewed_by_user_id, reviewed_at, "
        "version, updated_at"
    ),
    "confirmed_facts": "retracted_at, updated_at",
}

GRANTS = (
    f"GRANT SELECT, INSERT ON medical_documents, document_versions, document_events, "
    f"document_classifications, extraction_corrections, confirmed_facts, "
    f"vault_domain_events TO {APP_ROLE}",
    f"GRANT SELECT, INSERT, DELETE ON document_tags TO {APP_ROLE}",
    f"GRANT SELECT ON document_pages, extraction_runs, extracted_items, extracted_fields "
    f"TO {APP_ROLE}",
    *(f"GRANT UPDATE ({cols}) ON {t} TO {APP_ROLE}" for t, cols in _APP_UPDATE_COLUMNS.items()),
    # Worker
    f"GRANT USAGE ON SCHEMA public TO {WORKER_ROLE}",
    *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {WORKER_ROLE}" for t in VAULT_TABLES),
    f"GRANT SELECT, INSERT, UPDATE, DELETE ON background_jobs TO {WORKER_ROLE}",
    # Retention cleanup of expired sign-in challenges and rate-limit events.
    f"GRANT SELECT, DELETE ON otp_challenges, auth_rate_events TO {WORKER_ROLE}",
)

APP_CALLABLE = ("mealth_can_access_member(uuid,uuid)", "mealth_can_access_document(uuid,uuid)")
WORKER_CALLABLE = ("mealth_job_family_id()",)


def _upgrade() -> list[str]:
    statements = [
        f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{WORKER_ROLE}') THEN
                CREATE ROLE {WORKER_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS
                    NOCREATEDB NOCREATEROLE NOREPLICATION;
            END IF;
        END $$""",
    ]
    statements += list(HELPER_FUNCTIONS.values())
    statements += [f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC" for sig in HELPER_FUNCTIONS]
    statements += [f"GRANT EXECUTE ON FUNCTION {sig} TO {APP_ROLE}" for sig in APP_CALLABLE]
    statements += [f"GRANT EXECUTE ON FUNCTION {sig} TO {WORKER_ROLE}" for sig in WORKER_CALLABLE]
    # Append-only provenance, even for the table owner's ad-hoc sessions.
    statements += [
        f"""CREATE TRIGGER trg_{t}_append_only BEFORE UPDATE ON {t}
            FOR EACH ROW EXECUTE FUNCTION mealth_audit_append_only()"""
        for t in ("extraction_corrections", "document_events")
    ]
    statements += [f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY" for t in VAULT_TABLES]
    statements += list(POLICIES)
    statements += list(GRANTS)
    return statements


def _downgrade() -> list[str]:
    statements = [f"REVOKE ALL ON {t} FROM {APP_ROLE}, {WORKER_ROLE}" for t in VAULT_TABLES]
    statements += [
        f"REVOKE ALL ON background_jobs, otp_challenges, auth_rate_events FROM {WORKER_ROLE}",
        f"REVOKE USAGE ON SCHEMA public FROM {WORKER_ROLE}",
    ]
    statements += [
        f"DROP TRIGGER IF EXISTS trg_{t}_append_only ON {t}"
        for t in ("extraction_corrections", "document_events")
    ]
    statements += [
        f"DROP POLICY IF EXISTS {policy.split()[2]} ON {policy.split()[4]}" for policy in POLICIES
    ]
    statements += [f"DROP FUNCTION IF EXISTS {sig}" for sig in reversed(HELPER_FUNCTIONS)]
    return statements


VAULT_UPGRADE = _upgrade()
VAULT_DOWNGRADE = _downgrade()
