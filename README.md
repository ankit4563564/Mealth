# Mealth

**Mealth** is a premium family health intelligence platform. It makes a family's medical
information easy to organise, understand, retrieve and coordinate, through one calm
Android app and a natural conversational interface ("Ask Mealth").

This repository is a monorepo:

| Path | What |
| --- | --- |
| [`android/`](android) | Native Android app — Kotlin, Jetpack Compose, MVVM, Hilt, Room, Retrofit, WorkManager |
| [`backend/`](backend) | API — Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL job queue |
| [`infrastructure/`](infrastructure) | Local PostgreSQL 16 + pgvector and S3-compatible storage (Docker Compose) |
| [`docs/`](docs) | Product, design, architecture, API, database, security, testing, decisions, roadmap |
| [`scripts/`](scripts) | Developer commands |

Status: **M0 — Foundation**. See [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md).

## Prerequisites

| Tool | Version | Used for |
| --- | --- | --- |
| Docker + Docker Compose v2 | recent | Local PostgreSQL and object storage |
| [uv](https://docs.astral.sh/uv/) | 0.11+ | Python toolchain and dependencies |
| Python | 3.12 or 3.13 (uv can install it) | Backend |
| JDK | 17 or newer | Android build (Gradle toolchain targets 17) |
| Android Studio / Android SDK | SDK Platform 36 | Android app |

## Quick start

### 1. Configure

```bash
cp .env.example .env
```

The defaults are local-only placeholders; the API refuses to start with them in staging
or production.

### 2. Start local infrastructure

```bash
scripts/dev-up.sh
```

This starts PostgreSQL 16 with pgvector on `127.0.0.1:5432` and an S3-compatible store
(SeaweedFS) on `127.0.0.1:8333`, waits until both are healthy, and creates the private
`mealth-documents` bucket. Data persists in Docker volumes.

```bash
scripts/dev-down.sh               # stop (keeps data)
scripts/dev-reset.sh              # stop and DELETE local data (asks for confirmation)
```

### 3. Run the API

```bash
cd backend && uv sync && cd ..
scripts/run-api.sh
```

`run-api.sh` applies migrations and serves the API with auto-reload on http://127.0.0.1:8000.

```bash
curl http://127.0.0.1:8000/health/live
curl http://127.0.0.1:8000/health/ready
curl http://127.0.0.1:8000/api/v1/health
```

Interactive API docs: http://127.0.0.1:8000/docs (disabled in production).

Run a background worker (no job types are registered yet):

```bash
cd backend && uv run python -m app.workers
```

### 4. Run backend checks

```bash
scripts/test-backend.sh           # ruff format + lint, mypy --strict, unit + integration tests
scripts/test-backend.sh --unit    # without Docker infrastructure
```

### 5. Build and run the Android app

Open `android/` in Android Studio and run the `app` configuration on an emulator, or:

```bash
cd android
./gradlew assembleDebug
./gradlew installDebug            # with an emulator/device connected
./gradlew testDebugUnitTest
./gradlew lintDebug
```

The debug build calls `http://10.0.2.2:8000/` (the emulator's alias for your machine),
so start the API first. For a physical device on the same network:

```bash
./gradlew installDebug -Pmealth.apiBaseUrl.debug=http://<your-computer-ip>:8000/
```

and add that host to `app/src/debug/res/xml/network_security_config.xml` (cleartext is
only allowed for explicitly listed development hosts) and run the API with
`--host 0.0.0.0`.

Kotlin style:

```bash
scripts/lint-android.sh
```

### 6. Build the API container

```bash
docker build -t mealth-api backend
docker run --rm --network host --env-file .env mealth-api alembic upgrade head
docker run --rm --network host --env-file .env mealth-api
```

## API endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health/live` | Liveness (process is up) |
| GET | `/health/ready` | Readiness: PostgreSQL + pgvector + object storage; 503 with per-check status when not ready |
| GET | `/api/v1/health` | API status for clients: service, version, API version |

## Documentation

- Product: [vision](docs/product/PRODUCT_VISION.md) · [design system](docs/product/DESIGN_SYSTEM.md)
- Architecture: [system](docs/architecture/SYSTEM_ARCHITECTURE.md) · [repository](docs/architecture/REPOSITORY_STRUCTURE.md) · [Android](docs/architecture/ANDROID_ARCHITECTURE.md) · [backend](docs/architecture/BACKEND_ARCHITECTURE.md)
- [API conventions](docs/api/API_CONVENTIONS.md) · [Database conventions](docs/database/DATABASE_CONVENTIONS.md)
- [Security and privacy](docs/security/SECURITY_AND_PRIVACY.md) · [Testing strategy](docs/testing/TESTING_STRATEGY.md)
- [Technology decisions (ADRs)](docs/decisions/TECHNOLOGY_DECISIONS.md) · [Roadmap](docs/IMPLEMENTATION_ROADMAP.md) · [Development workflow](docs/DEVELOPMENT_WORKFLOW.md)

## Privacy

Never put real patient data in this repository, in tests, fixtures, screenshots or issues.
Use synthetic data only. See [SECURITY_AND_PRIVACY.md](docs/security/SECURITY_AND_PRIVACY.md).
