# Repository Structure

Mealth is a monorepo. The repository root **is** the `mealth/` directory from the original
specification.

```
.
├── android/                     Native Android app (Kotlin, Jetpack Compose)
│   ├── app/
│   │   ├── build.gradle.kts     Module build: SDK levels, build types, dependencies
│   │   ├── proguard-rules.pro
│   │   └── src/
│   │       ├── main/java/com/mealth/app/   Source (see ANDROID_ARCHITECTURE.md)
│   │       ├── main/res/                   Resources, bundled fonts, security XML
│   │       ├── debug/res/xml/              Debug-only network security config
│   │       ├── test/                       JVM unit tests
│   │       └── androidTest/                Instrumented tests
│   ├── gradle/libs.versions.toml           Version catalog (all dependency versions)
│   ├── gradle/wrapper/                     Gradle wrapper (8.14.3)
│   ├── build.gradle.kts, settings.gradle.kts, gradle.properties
│   └── gradlew, gradlew.bat
│
├── backend/                     FastAPI service (Python 3.12+)
│   ├── app/
│   │   ├── main.py              App factory (uvicorn app.main:create_app --factory)
│   │   ├── core/                Config, logging, middleware, errors, database, storage
│   │   ├── api/                 Health probes; api/v1 versioned routers
│   │   ├── db/                  Declarative base, column mixins, model registry
│   │   ├── modules/             Business modules (one package per domain; empty until the first milestone)
│   │   ├── integrations/        Adapters for external providers (AI, OCR); empty until needed
│   │   └── workers/             PostgreSQL job queue, worker loop, job model
│   ├── migrations/              Alembic environment, helpers, versions/
│   ├── tests/                   unit/ (no infrastructure) and integration/ (PostgreSQL)
│   ├── pyproject.toml, uv.lock  Dependencies (locked with uv)
│   ├── alembic.ini
│   └── Dockerfile
│
├── infrastructure/
│   ├── docker/compose.yaml      Local PostgreSQL + object storage
│   ├── docker/seaweedfs/        Object storage entrypoint
│   └── database/init/           One-time SQL for a fresh local database
│
├── docs/                        Product, architecture, API, database, decisions, security, testing
├── scripts/                     Developer commands (dev-up, test-backend, run-api, …)
├── .github/workflows/ci.yml     Continuous integration
├── .env.example                 Configuration template (placeholders only)
├── .editorconfig, .gitignore
└── README.md
```

## Deviations from the original specification

| Change | Reason |
| --- | --- |
| No separate `mealth/` folder; the repo root is the monorepo root | The Git repository itself is the project root. |
| `android/gradle/` contains `libs.versions.toml` **and** `wrapper/` | Standard Gradle layout. |
| Added `backend/app/db/` | Separates ORM base/mixins from `core/` runtime plumbing and from business `modules/`. |
| `backend/app/modules/` and `integrations/` exist but are empty | The spec asks for them; they are filled by the first feature milestones rather than with placeholder code. |
| No `core/model` package on Android | Nothing belongs there yet. Shared result/error types live in `core/common`; domain models in `domain/model`. The package is created when a cross-feature UI model appears. |
| MinIO replaced by SeaweedFS for local storage | See ADR-007 in [TECHNOLOGY_DECISIONS.md](../decisions/TECHNOLOGY_DECISIONS.md). |
| Added `docs/product/DESIGN_SYSTEM.md`, `docs/api/API_CONVENTIONS.md`, `docs/DEVELOPMENT_WORKFLOW.md` | Required by the design, API and project-management sections of the brief. |

## Where new code goes

| You are adding… | Put it in… |
| --- | --- |
| A backend business capability (e.g. family members) | `backend/app/modules/<domain>/` (models, schemas, service, router), registered in `api/v1/router.py` |
| A call to an external provider | `backend/app/integrations/<capability>/` behind a protocol |
| A background job | Handler in the owning module; registered in `app/workers/__main__.py` |
| A database change | New Alembic revision in `backend/migrations/versions/` |
| An Android screen | `feature/<name>/` (Route, Screen, ViewModel) and register it in `MealthNavHost` |
| An Android API call | `data/remote` (Retrofit + DTO) → `data/repository` → `domain` interface |
| A reusable UI element | `core/designsystem/component/` |
