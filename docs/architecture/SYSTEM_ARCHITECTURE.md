# System Architecture

## Overview

```
┌─────────────────────────────┐          HTTPS / JSON (REST, /api/v1)
│ Android app (Kotlin/Compose)│ ───────────────────────────────────────┐
│  • UI (Compose, MVVM, UDF)  │                                        ▼
│  • Room (offline cache)     │                     ┌──────────────────────────────────┐
│  • WorkManager (sync/remind)│                     │ Mealth API (FastAPI, modular     │
│  • Keystore (local secrets) │                     │ monolith)                        │
│  • On-device voice (planned)│                     │  • api/v1 routers                │
└─────────────────────────────┘                     │  • modules/* (domain logic)      │
                                                    │  • integrations/* (AI, OCR, S3)  │
                                                    └───────┬───────────────┬──────────┘
                                                            │               │
                              SQL (psycopg 3, async)        │               │ S3 API (signed)
                                                            ▼               ▼
                                         ┌──────────────────────┐  ┌──────────────────────┐
                                         │ PostgreSQL 16        │  │ Private object store │
                                         │  • relational data   │  │ (S3-compatible)      │
                                         │  • pgvector          │  │  • documents, scans  │
                                         │  • full-text search  │  └──────────────────────┘
                                         │  • background_jobs   │
                                         └──────────┬───────────┘
                                                    │ claim / lease (SKIP LOCKED)
                                         ┌──────────▼───────────┐
                                         │ Worker processes     │
                                         │ (python -m           │
                                         │  app.workers)        │
                                         └──────────────────────┘
```

## Components

| Component | Responsibility | Status |
| --- | --- | --- |
| Android app | All user interaction; offline cache; reminders; on-device voice. | Foundation shell |
| Mealth API | Authentication, authorisation, family data, documents, AI orchestration. | Foundation: config, logging, errors, health |
| PostgreSQL | System of record, embeddings (pgvector), search (FTS), job queue. | Running; first migration applied |
| Object storage | Original documents and derived files (thumbnails, OCR text). | Running locally (SeaweedFS) |
| Workers | OCR, extraction, embeddings, notifications, retention. | Queue + worker loop implemented; no job kinds yet |
| AI providers | OCR, extraction, LLM answers behind replaceable adapters. | Not started (ADR-008) |

## Communication boundaries

1. **App ↔ API**: versioned REST (`/api/v1`), JSON, standard error envelope
   ([API_CONVENTIONS.md](../api/API_CONVENTIONS.md)). The app never talks to the database,
   object storage or AI providers directly.
2. **API ↔ object storage**: only the API holds storage credentials. Clients upload and
   download through short-lived pre-signed URLs, scoped to one object, issued after an
   authorisation check (Vault milestone).
3. **API ↔ workers**: through the `background_jobs` table only. A job is enqueued in the
   same transaction as the business change that requires it, so neither can exist
   without the other. Payloads contain identifiers, never medical content.
4. **API/workers ↔ AI providers**: through `integrations/` adapters with a narrow,
   typed interface. Provider choice is configuration (ADR-008).

## Key data flows (target)

**Document upload → searchable record**

1. App requests an upload slot → API authorises (family + member), creates a `documents`
   row (`status=pending_upload`) and returns a pre-signed PUT URL.
2. App uploads directly to object storage, then confirms → API verifies the object
   (size, checksum, content type) and enqueues `documents.process` (idempotency key =
   document ID).
3. Worker: OCR → structured extraction → embeddings (pgvector) → FTS index →
   `status=ready`. Each step is idempotent and retried with backoff.
4. App syncs via WorkManager and shows the document in the Vault and Timeline.

**Ask Mealth question**

1. App sends the question (text, or a transcript produced on-device).
2. API retrieves candidate passages from the **asking user's authorised family only**
   (hybrid: FTS + pgvector), then calls the configured LLM adapter with those passages.
3. The answer is returned with citations (document IDs + page/region); unsupported
   questions get an explicit "I couldn't find this in your records."

## Deployment shape

- One container image for the API (`backend/Dockerfile`); the same image runs workers
  (`python -m app.workers`) and migrations (`alembic upgrade head`).
- Stateless API and workers scale horizontally; PostgreSQL and object storage are managed
  services in production (provider not yet chosen; see unresolved decisions).
- Migrations run as a separate release step before new code receives traffic; they must
  be backwards-compatible with the previous release (expand → migrate → contract).

## Cross-cutting concerns

| Concern | Approach |
| --- | --- |
| Configuration | Environment variables (`MEALTH_*`), validated at startup; unsafe production values refuse to boot. |
| Observability | JSON logs with request IDs (`X-Request-ID`); metrics/tracing via OpenTelemetry (later). |
| Health | `/health/live` (process), `/health/ready` (PostgreSQL + pgvector + object storage). |
| Security | See [SECURITY_AND_PRIVACY.md](../security/SECURITY_AND_PRIVACY.md). |
| Time | All timestamps are UTC (`timestamptz`); converted to the user's zone only in the UI. |

## Unresolved decisions

Tracked in [TECHNOLOGY_DECISIONS.md](../decisions/TECHNOLOGY_DECISIONS.md#unresolved-decisions).
