# Security and Privacy Architecture

Mealth stores some of the most sensitive data a family has. The baseline rule:

> **Medical data is never reachable through an unauthenticated endpoint, never leaves the
> family's authorised boundary without an explicit grant, and never appears in logs.**

Status legend: ✅ implemented in the foundation · 🔜 designed, implemented in a named milestone.

## 1. Authentication 🔜 (Identity milestone)

- Primary sign-in: phone number or email with one-time code; optional passkeys.
  Passwords are not stored by Mealth.
- Tokens: short-lived access token (≈15 min, JWT signed with an asymmetric key, `kid`
  rotation) plus a rotating, single-use refresh token stored hashed server-side, bound to a
  device record.
- Refresh-token reuse detection revokes the whole token family (stolen-token defence).
- Rate limiting and lockout on code requests and verification attempts.
- The app stores tokens encrypted with `SecretCipher` (Android Keystore); optional
  biometric unlock gates the app UI locally.

## 2. Authorisation 🔜

- Roles per family membership: `owner`, `manager` (can edit), `viewer`, and `carer`
  (scoped to specific members and capabilities).
- Every request resolves `(user, family, role, member scope)` in one dependency; services
  receive this context and cannot query without it.
- Deny by default; permissions are allow-lists per action.
- Cross-family access returns 404 (existence is not revealed).

## 3. Family-level data isolation 🔜 (with ✅ groundwork)

- ✅ Convention: every family-data table carries `family_id` and is filtered by it
  ([DATABASE_CONVENTIONS.md](../database/DATABASE_CONVENTIONS.md)).
- 🔜 PostgreSQL row-level security as a second barrier (application role ≠ table owner).
- 🔜 Automated tests for every endpoint asserting that another family's IDs yield 404.
- Search, embeddings and Ask Mealth retrieval are filtered by family **before** ranking,
  so no other family's passages can ever reach a prompt.

## 4. Medical document privacy 🔜 (Vault milestone)

- Object keys are random (`families/<family_uuid>/documents/<document_uuid>/<variant>`), never
  file names or personal data.
- The bucket is private: ✅ local storage rejects anonymous requests (verified: HTTP 403).
- Clients upload/download via pre-signed URLs valid for minutes and for one object, issued
  only after an authorisation check; downloads are audit-logged.
- Uploads are validated server-side (size limits, magic-byte content type, checksum) before
  processing; images are re-encoded to strip EXIF/GPS metadata.
- Thumbnails and OCR text are derived objects with the same access rules.

## 5. Secure object storage

- ✅ Provider-independent `ObjectStorage` interface; credentials only in the API/workers.
- ✅ HTTPS endpoint required outside local/test (startup validation).
- 🔜 Server-side encryption enabled at the provider (SSE with KMS-managed keys), versioning
  for accidental-deletion recovery, lifecycle rules for retention.
- 🔜 Separate buckets (or prefixes with distinct credentials) per environment.

## 6. Encryption

| Where | How |
| --- | --- |
| In transit | TLS 1.2+ everywhere; ✅ release app allows HTTPS only (network security config); ✅ debug cleartext limited to the emulator host/localhost. |
| At rest (server) | Managed PostgreSQL storage encryption + encrypted backups; object storage SSE. |
| Field-level (server) 🔜 | Highly sensitive identifiers (e.g. government health IDs, if ever stored) encrypted at the application layer with envelope encryption (KMS data keys). |
| At rest (device) | ✅ Keystore AES-256-GCM `SecretCipher` for small secrets. 🔜 SQLCipher for Room **before any medical record is cached on the device**; passphrase random, wrapped by Keystore. |
| Backups (device) | ✅ Android backup and device transfer disabled for app data. |

## 7. Session management 🔜

- Device list with last-seen time; users can revoke any device.
- Sign-out revokes the refresh token server-side and wipes local caches and keys.
- Sensitive actions (sharing, export, deletion) require recent authentication.
- Idle app lock (configurable) for shared family devices.

## 8. Audit trails 🔜

- Append-only `audit_events` for security events: sign-in, token refresh anomalies, role
  changes, share grants/revocations, document view/download/export, deletions.
- Records actor, family, target ID, action, outcome, timestamp, request ID; **no content**.
- Owners can see their family's access history in the app.
- ✅ Every request already carries a request ID in logs and responses.

## 9. Secret management

- ✅ No secrets in the repository; `.env` is git-ignored; `.env.example` has local-only
  placeholders.
- ✅ The API refuses to start in staging/production with the local development credentials,
  wildcard/HTTP CORS, debug mode, or an HTTP storage endpoint.
- Production secrets come from the platform's secret manager and are injected as
  environment variables; rotated on a schedule and on staff changes.
- Android signing keys live outside the repository (Play App Signing).

## 10. AI / OCR input isolation 🔜 (Document Intelligence and Ask milestones)

- **Prompt-injection posture:** document text is untrusted data. It is passed to models only
  inside clearly delimited data sections, never concatenated into instructions; model
  output is parsed against strict schemas (Pydantic) and never executed.
- Tools available to the LLM (if any) are read-only and scoped to the caller's family.
- Retrieval happens before generation and is family-filtered (see §3).
- Provider adapters must be configured for **zero data retention** and no training on
  customer data; providers are recorded per request for audit.
- PII minimisation: only the passages needed for an answer are sent.
- OCR and parsing of user files run in worker processes with resource limits (memory, time,
  page count) to contain malicious or malformed documents.
- Voice commands are processed on-device by default.

## 11. Data deletion

- Members can be removed; documents deleted (soft, with an undo window, then hard delete
  of rows and objects by a retention job).
- Account/family deletion: immediate revocation of access, hard deletion of rows, objects,
  embeddings and derived data within a defined window (target ≤ 30 days including
  backups' expiry), with a confirmation record that contains no medical data.
- Data export (portable format) is available before deletion.

## 12. Backup and recovery 🔜

- PostgreSQL: managed point-in-time recovery (PITR) with ≥ 7-day window; daily snapshots
  retained 30 days; encrypted; restore tested quarterly.
- Object storage: versioning + replication to a second location.
- Targets (initial): RPO ≤ 15 minutes, RTO ≤ 4 hours.
- Deleted-user data in backups expires with the backup retention window and is never
  restored into production.

## Logging and telemetry rules (✅ enforced in foundation code)

- No request/response bodies, query strings or validation input values in logs or error
  responses.
- Logs carry identifiers and outcomes only.
- Debug HTTP logging on Android is request-line only and absent from release builds.
- Crash reporting (when added) must scrub user content and be opt-in where required.

## Threats explicitly considered

| Threat | Primary controls |
| --- | --- |
| Cross-family data access (IDOR) | `family_id` scoping, 404 on foreign IDs, RLS, isolation tests |
| Stolen phone | Keystore-wrapped keys, encrypted DB, app lock, remote device revoke |
| Stolen refresh token | Rotation + reuse detection, device binding |
| Leaked object URL | Short expiry, single-object scope, private bucket |
| Prompt injection via documents | Data/instruction separation, schema-validated output, no write tools |
| Insider/log exposure | No content in logs, audited admin access, least privilege |
| Misconfigured deployment | Startup validation of unsafe settings, readiness checks |

## Compliance (unresolved)

Applicable regimes depend on launch markets (e.g. India DPDP Act 2023; GDPR; HIPAA only if
acting for US covered entities). A legal review, a data-protection impact assessment and a
data-processing register are required before any real user data is processed.
