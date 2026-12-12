# Implementation Roadmap

Each milestone ends with working, tested, documented software. Milestones are tracked as
GitHub milestones with the same names (`M0`, `M1`, …); issues are labelled by area
(`android`, `backend`, `infra`, `design`, `security`, `docs`).

## M0 — Foundation ✅

- Monorepo, docs, CI, local infrastructure (PostgreSQL + pgvector, S3-compatible storage).
- Backend: config validation, structured logging, request IDs, error envelope, DB and
  storage clients, health/readiness, Alembic, PostgreSQL job queue with worker loop.
- Android: Compose shell, design tokens and first components, navigation, Hilt, Retrofit,
  Room, DataStore, WorkManager wiring, Keystore cipher, onboarding → home with live API status.

**Exit criteria:** backend checks green; CI green including the Android build (first verified
by CI because the sandbox cannot reach Google Maven).

## M1 — Identity, families and access control ✅ (see limitations below)

- Users, devices, OTP sign-in, access/refresh tokens with rotation and reuse detection.
- Families, members (people cared for, who may not have accounts), memberships and roles.
- Authorisation dependency, `audit_events`, row-level security, isolation test suite.
- Android: sign-in, family setup, member profiles, encrypted token storage, app lock.
- **Gate:** SQLCipher-encrypted Room before any member data is cached. ✅

Delivered without the app lock (moved to M2). Known limitations: the instrumented SQLCipher
test has not run on a device yet; `auth_rate_events` and expired challenges need a cleanup
job; the audit chain serialises writes; authentication tables are protected by grants and
hashing rather than RLS. See [ACCESS_CONTROL.md](security/ACCESS_CONTROL.md) and
[AUDIT_LOGGING.md](security/AUDIT_LOGGING.md).

## M2 — Medical Vault

- Carried over from M1: biometric / idle app lock; cleanup jobs for expired OTP challenges and rate events.

- Documents model, pre-signed uploads/downloads, validation, EXIF stripping, thumbnails.
- Android: capture (camera/scanner) and import, upload queue with WorkManager retry,
  per-member document shelf, viewer, soft delete with undo.

## M3 — Document Intelligence (OCR + extraction)

- Integrations: `OcrEngine`, `StructuredExtractor` protocols + first adapters; model registry.
- Job pipeline: OCR → classification (report / prescription / bill / scan) → structured
  extraction (lab values, dates, providers) → FTS index.
- Human review UI for low-confidence fields; evaluation set and quality thresholds.

## M4 — Ask Mealth (text)

- Embeddings (pgvector HNSW), hybrid retrieval scoped by family, answer generation with
  citations, refusal when not found, conversation history per user.
- Android: Ask screen with cited document chips.

## M5 — Prescriptions and Medication Management

- Prescription parsing to medication plans; schedules in local wall-clock time + zone.
- Reminders (WorkManager / exact alarms), dose logging, adherence, refill estimates.
- Offline-first sync of schedules and logs (`sync_cursors`).

## M6 — Voice (offline-first, multilingual)

- ADR-010 evaluation → engine choice; on-device ASR; Kotlin command engine; TTS responses.
- Voice medication assistance: "Has Dad taken his morning tablets?", "Mark as taken".

## M7 — Timeline, insights, appointments and investigations

- Unified timeline; trends for extracted lab values; appointments and pending tests with
  reminders.

## M8 — Secure sharing

- Time-limited, scoped share links/grants for carers and clinicians; access log visible to
  owners; revocation.

## M9 — Production readiness

- Cloud deployment (U2), backups/PITR drills, monitoring and alerting, load tests,
  penetration test, privacy review, Play Store release pipeline.

## Cross-cutting backlog

- OpenAPI contract snapshot test; dependency update automation; Compose screenshot tests;
  localisation and Indic script fonts; accessibility audit each milestone.
