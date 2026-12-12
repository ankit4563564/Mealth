# Security and Privacy Architecture

Mealth stores some of the most sensitive data a family has. The baseline rule:

> **Medical data is never reachable through an unauthenticated endpoint, never leaves the
> family's authorised boundary without an explicit grant, and never appears in logs.**

Status legend: ✅ implemented in the foundation · 🔜 designed, implemented in a named milestone.

## 1. Authentication ✅ (M1)

- Sign-in with phone number or email and a one-time code; no passwords. Codes are random,
  expire in 10 minutes, allow 5 attempts, are stored only as keyed hashes and are rate-limited
  per identifier, per IP and by resend cooldown. Delivery is behind a replaceable provider
  ([OTP_DELIVERY.md](OTP_DELIVERY.md)).
- 15-minute access tokens (JWT, HS256; the signing secret rotates by keeping the previous one valid for one token lifetime) and
  rotating single-use refresh tokens stored as keyed hashes, bound to a device session;
  refresh-token reuse revokes the session.
- Account recovery with one-time recovery codes.
- The app stores tokens encrypted with `SecretCipher` (Android Keystore).
- 🔜 Biometric / idle app lock (not in M1). 🔜 Passkeys.
- Details: [AUTHENTICATION.md](AUTHENTICATION.md).

## 2. Authorisation ✅ (M1)

- Roles per family membership: `owner`, `admin`, `caregiver` (scoped to assigned family
  members) and `member`; permissions are allow-lists in one table.
- Every family endpoint resolves the caller's membership from the database; client-supplied
  family IDs are never trusted. Cross-family access returns 404; missing permissions return
  403 and are audit-logged.
- Details: [ACCESS_CONTROL.md](ACCESS_CONTROL.md).

## 3. Family-level data isolation ✅ (M1)

- Every family-data table carries `family_id`
  ([DATABASE_CONVENTIONS.md](../database/DATABASE_CONVENTIONS.md)).
- ✅ PostgreSQL row-level security as a second barrier: the API runs as `mealth_app` (no
  superuser, no `BYPASSRLS`, owns no tables) with a transaction-scoped user context and
  restrictive context-required policies. Tested directly against the database.
- ✅ Isolation tests with two families for every M1 endpoint.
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
| At rest (device) | ✅ Keystore AES-256-GCM `SecretCipher` for tokens. ✅ SQLCipher-encrypted Room database (M1); random 32-byte passphrase wrapped by the Keystore, destroyed on sign-out, recreated if the Keystore key is invalidated. Room alone does not encrypt. |
| Backups (device) | ✅ Android backup and device transfer disabled for app data. |

## 7. Session management ✅ (M1)

- ✅ Device list with last-active time; users can revoke any device or all others.
- ✅ Sign-out revokes the session server-side and wipes the local token store, the encrypted
  database and its key.
- ✅ Generating recovery codes requires a sign-in within the last 15 minutes; 🔜 the same for
  sharing, export and deletion when they exist.
- 🔜 Idle app lock for shared family devices.

## 8. Audit trails ✅ (M1)

- ✅ Append-only, hash-chained `audit_events` for sign-in, token reuse, recovery, family,
  invitation, role and access changes, profile views and denied permission checks.
- ✅ Records identifiers and outcomes only: **no codes, tokens, contact details or medical
  content**.
- ✅ Owners and admins can read their family's audit log through the API.
- Details: [AUDIT_LOGGING.md](AUDIT_LOGGING.md).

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
