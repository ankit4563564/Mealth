# Technology Decisions

Architecture Decision Records (ADRs). Each decision is **Accepted** unless marked otherwise.
Change a decision by adding a new ADR that supersedes it.

---

## ADR-001 — Native Android with Kotlin and Jetpack Compose

**Context.** The first platform is Android. The product needs on-device speech, secure key
storage, background reminders and a highly polished, accessible UI.
**Decision.** Native Kotlin + Jetpack Compose + Material 3 (customised), MVVM with
unidirectional data flow.
**Consequences.** Best access to Keystore, WorkManager, TextToSpeech and native ML runtimes.
An iOS client later will need its own UI (a shared Kotlin Multiplatform domain layer can
be evaluated then).

## ADR-002 — Hilt for dependency injection

**Decision.** Hilt (Dagger) with KSP, `hilt-navigation-compose` and `hilt-work`.
**Why.** Standard for Android, compile-time verified graph, first-class ViewModel and
WorkManager integration. Manual DI was considered; it becomes unwieldy at 12 modules.
**Consequences.** Annotation processing adds build time; versions of Kotlin, KSP and Hilt
must be upgraded together.

## ADR-003 — Backend as a modular monolith (FastAPI)

**Decision.** One FastAPI service organised by domain modules, deployed as one image (API +
workers via different commands). No microservices.
**Why.** Small team, one database, strong consistency needs (family permissions, documents,
jobs in one transaction). Python has the best ecosystem for OCR/AI integration.
**Consequences.** Module boundaries are enforced by convention and review; a module can be
extracted later if a real need arises.

## ADR-004 — PostgreSQL-backed background jobs (no Redis, Celery or Temporal yet)

**Decision.** A `background_jobs` table with `SKIP LOCKED` claims, leases, idempotency keys,
exponential backoff and lease recovery.
**Why.** Jobs can be enqueued in the same transaction as the data they process, so there are
no lost or orphaned jobs. One less system to run, secure and back up. Expected volume
(document processing per family) is far below PostgreSQL's limits.
**Revisit when.** Sustained job throughput, fan-out or long-running multi-step workflows
justify Temporal (workflows) or a broker.

## ADR-005 — PostgreSQL + pgvector + full-text search for retrieval

**Decision.** Store embeddings in PostgreSQL with pgvector (HNSW) and use built-in FTS for
keyword search; hybrid ranking in SQL.
**Why.** Retrieval must be filtered by family **before** ranking; doing it in one database
makes that filter impossible to forget and avoids syncing data to a separate vector store.
**Consequences.** Embedding dimension is fixed per column; store model name/version per
row to allow re-embedding.

## ADR-006 — SQLAlchemy 2 (async) with psycopg 3; Alembic migrations

**Decision.** Async SQLAlchemy ORM/Core with the psycopg 3 driver for both the app and
Alembic; deterministic constraint naming; migrations reviewed by hand.
**Why.** One driver everywhere, native async, good PostgreSQL feature coverage (JSONB,
arrays, `SKIP LOCKED`).

## ADR-007 — Local object storage: SeaweedFS instead of MinIO

**Context.** The brief suggested MinIO "where appropriate". During setup the `minio/minio`
images could not be pulled from Docker Hub (`pull access denied`, for `latest` and for
pinned release tags). MinIO announced in 2025 that its community edition would be
distributed as source only, so relying on its images is fragile.
**Decision.** Use **SeaweedFS** (`chrislusf/seaweedfs:4.57`, Apache-2.0) as the local
S3-compatible server, with a signed-request bucket bootstrap via the official AWS CLI image.
**Why.** Actively maintained, single container, S3 API compatible with boto3, private by
default when identities are configured (verified: anonymous requests get 403).
**Consequences.** The application only depends on the S3 API through `ObjectStorage`; production
can use AWS S3, Cloudflare R2, GCS (interoperability), Ceph or a self-hosted MinIO
build without code changes. Alternatives considered: Garage (also viable), LocalStack
(heavier, emulator semantics).

## ADR-008 — AI through replaceable provider adapters and a model registry

**Decision.** `backend/app/integrations/` will define narrow protocols per capability
(`OcrEngine`, `StructuredExtractor`, `Embedder`, `AnswerGenerator`). Concrete adapters are
selected by configuration. A **model registry** (configuration, not code) maps logical
roles (e.g. `extraction.default`, `embedding.default`) to provider + model ID + parameters.
**Rules.** No model IDs hard-coded in business logic; model IDs are only those the provider
actually publishes, verified at configuration time; every AI output stores the provider,
model and prompt version used; extraction returns schema-validated Pydantic objects.
**Status.** Interfaces are built in the Document Intelligence milestone; no provider is
chosen yet (see unresolved decisions).

## ADR-009 — Versioned REST API with a single error envelope

**Decision.** `/api/v1`, JSON `snake_case`, UTC ISO 8601 timestamps, cursor pagination,
idempotency keys for retried mutations, one error envelope. See
[API_CONVENTIONS.md](../api/API_CONVENTIONS.md).

## ADR-010 — Local-first voice (evaluation plan)

**Decision (direction).** Voice commands run on-device with no paid AI APIs for the initial
implementation: on-device ASR → deterministic Kotlin command engine → use cases →
Android `TextToSpeech` responses.
**Candidates to evaluate (Voice milestone):**

| Engine | Strengths | Concerns |
| --- | --- | --- |
| `sherpa-onnx` (k2-fsa) | Streaming ASR, keyword spotting, VAD and TTS in one runtime; Android/Kotlin bindings; many small multilingual models | Model quality varies by language; model size management |
| `whisper.cpp` | Strong multilingual accuracy, mature, quantised models | Not natively streaming; higher latency/CPU on low-end devices |
| Android `SpeechRecognizer` (on-device where available) | Zero model size | Availability and offline support vary by device/OEM; less control |
| Android `TextToSpeech` | Built in, multilingual, offline voices on most devices | Voice quality varies |
| Optional local TTS (e.g. sherpa-onnx VITS/Piper-style models) | Consistent voice, offline | App size |

**Evaluation criteria:** word error rate on medication vocabulary in target languages
(English, Hindi and other launch languages), latency on a low-end reference device, memory,
battery, model size, licence.
**Command engine:** grammar/intent matching in Kotlin (e.g. "mark Mum's evening tablet as
taken") with confirmation prompts for anything that changes data.

## ADR-011 — Security defaults

**Decision.** Validate configuration at startup and refuse unsafe production settings; no
content in logs; HTTPS-only release builds; Android backups disabled; Keystore-wrapped local
secrets; SQLCipher before caching any family data (done in M1, ADR-015). See
[SECURITY_AND_PRIVACY.md](../security/SECURITY_AND_PRIVACY.md).

## ADR-012 — Tooling and dependency pinning

**Decision.** Backend dependencies are locked with `uv.lock` (`uv sync --frozen` in CI and
images); version ranges in `pyproject.toml` allow controlled upgrades. Android versions are
centralised in `gradle/libs.versions.toml` and pinned to exact releases; Gradle wrapper
8.14.3. Docker images are pinned to version tags.
**Note.** The Android versions were chosen as a mutually compatible set of known stable
releases (AGP 8.11.1, Kotlin 2.1.21, KSP 2.1.21-2.0.2, Hilt 2.56.2, Compose BOM
2025.06.01). Maven Central artefacts were verified to exist; Google Maven artefacts (AGP,
AndroidX) could not be fetched from the build sandbox, so they are first verified by CI.
A dependency-update bot (Renovate or Dependabot) should move the set forward in groups.

## ADR-013 — OTP sign-in with server-checked sessions (M1)

**Decision.** Phone or email one-time codes, no passwords. Short-lived HS256 JWT access
tokens whose session row is checked on every request (so revocation is immediate), and
opaque rotating refresh tokens stored as keyed hashes with reuse detection. Delivery behind
an `OtpSender` port (development logger, signed webhook to a relay).
**Why.** Passwords are a poor fit for families sharing devices and for older relatives;
checking the session per request trades one indexed lookup for instant logout and device
revocation; a single API service needs no asymmetric keys yet.
**Revisit** when a second service must verify tokens (move to EdDSA/ES256 with `kid`).

## ADR-014 — PostgreSQL row-level security with a restricted role (M1)

**Decision.** The API connects as `mealth_app` (no superuser, no `BYPASSRLS`, owns no
tables); migrations run as the owner. The user ID is set per transaction with
`set_config(..., true)`; restrictive policies require it; permissive policies mirror the
role matrix through `SECURITY DEFINER` helpers. See
[ACCESS_CONTROL.md](../security/ACCESS_CONTROL.md).
**Why.** A second, independent barrier so that one missed check in the API cannot leak
another family's data; transaction-local settings are safe with connection pooling
(including PgBouncer in transaction mode).

## ADR-015 — SQLCipher for the Android database (M1)

**Decision.** Room runs on SQLCipher (`net.zetetic:sqlcipher-android`) through
`SupportOpenHelperFactory`, with a random 32-byte passphrase wrapped by an Android Keystore
AES-GCM key and stored in no-backup storage. The database is a disposable cache: an
invalidated key or sign-out deletes it.
**Why.** Room has no encryption of its own. Full-database encryption covers every table,
index and journal; treating the cache as disposable makes key loss a re-sync rather than
data loss.
**Cost.** About 4–8 MB of native libraries per ABI and a small CPU overhead per page.

---

## Unresolved decisions

| # | Decision | Needed by |
| --- | --- | --- |
| U1 | Launch markets and applicable regulation (DPDP, GDPR, HIPAA) and data residency | Before any real user data |
| U2 | Cloud provider for production (managed PostgreSQL with pgvector, object storage, KMS, secrets) | Deployment milestone |
| U3 | Identity: build on the API (OTP + passkeys) vs. a managed identity provider | Identity milestone |
| U4 | OCR engine(s): on-server open source (e.g. PaddleOCR / Tesseract) vs. cloud document AI; handwriting support | Document Intelligence |
| U5 | LLM and embedding providers/models, with zero-retention terms; self-hosted option | Document Intelligence / Ask |
| U6 | Voice engine and model set per language (ADR-010 evaluation) | Voice milestone |
| U7 | Launch languages and scripts (font coverage for Indic scripts) | Localisation |
| U8 | Medication/drug reference data source and licensing | Prescription Intelligence |
| U9 | Push notifications provider (FCM) and its privacy posture for reminder content | Medication Management |
| U10 | Crash reporting/analytics vendor and consent model | Before beta |
