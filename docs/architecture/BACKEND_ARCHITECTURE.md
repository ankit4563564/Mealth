# Backend Architecture

## Stack

| Concern | Choice |
| --- | --- |
| Runtime | Python 3.12+ (CI and image: 3.12) |
| Web framework | FastAPI 0.168 on Uvicorn |
| Validation & settings | Pydantic 2.14, pydantic-settings 2.16 |
| Database access | SQLAlchemy 2.1 (async) with psycopg 3 |
| Migrations | Alembic 1.20 |
| Object storage | boto3 (S3 API) behind the `ObjectStorage` protocol |
| Packaging | uv with a committed `uv.lock` |
| Quality | ruff (format + lint), mypy `--strict`, pytest |

## Shape: a modular monolith

One deployable service, organised by domain modules with explicit boundaries. Splitting
into services is deferred until a real scaling or isolation need appears (ADR-003).

```
app/
├── main.py            create_app(): logging, middleware, error handlers, routers, lifespan
├── core/
│   ├── config.py      Settings (MEALTH_*), validated; unsafe deployed configs refuse to start
│   ├── logging.py     JSON/console formatters; request ID context
│   ├── middleware.py  Request ID + one log line per request (no bodies, no query strings)
│   ├── errors.py      Error envelope, ApiError, exception handlers
│   ├── database.py    Async engine (UTC, statement timeout), session scope, readiness check
│   ├── storage.py     ObjectStorage protocol + S3 implementation
│   └── state.py       AppResources (settings, engine, session factory, storage)
├── api/
│   ├── deps.py        Resources, DbSession dependencies
│   ├── health.py      /health/live, /health/ready (unversioned, for orchestrators)
│   └── v1/            Versioned API; router.py aggregates module routers
├── db/                Declarative Base, naming conventions, column mixins, model registry
├── modules/           Business domains (family, vault, documents, ask, …) — added per milestone
├── integrations/      External provider adapters (AI, OCR) — added per milestone
└── workers/           Job model, queue operations, worker loop, `python -m app.workers`
```

### Module layout (convention for every business module)

```
modules/<domain>/
├── models.py     SQLAlchemy models (import them in app/db/models.py)
├── schemas.py    Pydantic request/response models (the API contract)
├── service.py    Business rules; receives an AsyncSession; no HTTP types
├── router.py     FastAPI routes; authorisation; maps service results to schemas
└── jobs.py       Background job handlers (optional)
```

Rules: routers stay thin; services never import FastAPI; modules talk to each other
through service functions, not each other's tables; every query on family-owned data is
scoped by an authorised `family_id` (see Security).

## Request lifecycle

1. `RequestContextMiddleware` assigns or accepts a validated `X-Request-ID`, binds it to
   the logging context, and returns it in the response.
2. CORS (only if `MEALTH_CORS_ALLOWED_ORIGINS` is set).
3. Route dependencies: resources, DB session (`DbSession` commits on success, rolls back
   on error), and later authentication.
4. Errors become the standard envelope; unexpected exceptions are logged with the request
   ID and returned as a generic `internal_error`.

## Configuration

All settings come from environment variables with the `MEALTH_` prefix (or `.env` in
development). Validation at startup enforces:

- `database_url` must use `postgresql+psycopg`.
- In `staging`/`production`: debug off; no wildcard or non-HTTPS CORS origins; HTTPS object
  storage endpoint; local-development credentials rejected.
- OpenAPI docs (`/docs`, `/openapi.json`) are disabled in production.

## Health endpoints

| Endpoint | Purpose | Checks |
| --- | --- | --- |
| `GET /health/live` | Liveness: restart the process if this fails | None (process responds) |
| `GET /health/ready` | Readiness: route traffic only when 200 | PostgreSQL reachable, `vector` extension installed, object storage bucket reachable with credentials; each check time-limited; 503 with per-check status otherwise |
| `GET /api/v1/health` | Client-facing API status | Service name, version, API version |

Readiness failures return generic reasons (`unavailable`, `timed out`); details are logged.

## Background jobs (PostgreSQL-backed)

Table `background_jobs` + `app/workers/queue.py`:

- **Idempotent enqueue**: unique `(kind, idempotency_key)`; re-enqueue returns the existing job.
- **Transactional enqueue**: enqueue in the caller's transaction (no orphan jobs).
- **Exclusive claim**: `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1)`.
- **Leases**: `locked_by` + `lease_expires_at`; `extend_lease()` heartbeat; only the lease
  holder can complete or fail a job.
- **Recovery**: `recover_expired_leases()` re-queues jobs from crashed workers.
- **Retries**: exponential backoff (2ˢ… capped at 1 h) up to `max_attempts`, then `dead`.
- Delivery is at-least-once: handlers must be idempotent.
- Worker runs claim / handle / finish in three short transactions so no connection is held
  during slow provider calls.

Why not Redis/Celery/Temporal: see ADR-004.

## Testing

`tests/unit` (no infrastructure) and `tests/integration` (real PostgreSQL with pgvector;
marked `integration`, skipped when `MEALTH_TEST_DATABASE_URL` is unset). See
[TESTING_STRATEGY.md](../testing/TESTING_STRATEGY.md).

## Operations

- Image: multi-stage, non-root user, `HEALTHCHECK` on `/health/live`.
- Migrations run as an explicit release step (`alembic upgrade head`), never at container start.
- Workers: `python -m app.workers` (same image), stopped gracefully on SIGTERM.
