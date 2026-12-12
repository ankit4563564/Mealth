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

Status: **M1 — Identity, families and access control** (on top of M0 — Foundation). See [docs/IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md).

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

`run-api.sh` applies migrations (as the owner role) and serves the API with auto-reload on
http://127.0.0.1:8000, connected as the restricted `mealth_app` role that `dev-up.sh` creates.

Sign-in codes are not sent anywhere locally: the development OTP provider writes them to the
API's log (`DEVELOPMENT OTP ... code 123456`). `scripts/smoke-auth.sh` runs the whole
sign-in → create family → logout flow against a running API.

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

End-to-end tests of the app's networking and auth code against a running local API:

```bash
scripts/run-api.sh 2>&1 | tee /tmp/mealth-api.log      # in another terminal
cd android
MEALTH_E2E_BASE_URL=http://127.0.0.1:8000/ MEALTH_E2E_OTP_LOG=/tmp/mealth-api.log ./gradlew testDebugUnitTest
```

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

Every `/api/v1` endpoint except health and the sign-in endpoints needs a bearer access
token; family endpoints also check membership and role (see
[ACCESS_CONTROL.md](docs/security/ACCESS_CONTROL.md)).

| Method | Path | Description |
| --- | --- | --- |
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | Dependency readiness |
| GET | `/api/v1/health` | API status |
| POST | `/api/v1/auth/otp/request` | Send a sign-in code to a phone number or email address |
| POST | `/api/v1/auth/otp/verify` | Verify a sign-in code and start a device session |
| POST | `/api/v1/auth/token/refresh` | Exchange a refresh token for a new token pair (rotation) |
| POST | `/api/v1/auth/logout` | Sign out this device |
| POST | `/api/v1/auth/recovery` | Sign in with a recovery code; signs out every other device |
| GET | `/api/v1/users/me` | My profile |
| PATCH | `/api/v1/users/me` | Update profile |
| PUT | `/api/v1/users/me/active-family` | Switch the active family |
| POST | `/api/v1/users/me/recovery-codes` | Generate a new set of recovery codes (shown once) |
| GET | `/api/v1/devices` | My signed-in devices |
| DELETE | `/api/v1/devices/{device_id}` | Sign out one device |
| POST | `/api/v1/devices/revoke-others` | Sign out every other device |
| GET | `/api/v1/families` | My families |
| POST | `/api/v1/families` | Create a family (you become its owner) |
| GET | `/api/v1/families/{family_id}` | A family |
| PATCH | `/api/v1/families/{family_id}` | Rename |
| POST | `/api/v1/families/{family_id}/transfer-ownership` | Make another member the owner (you become an administrator) |
| POST | `/api/v1/families/{family_id}/leave` | Leave a family |
| GET | `/api/v1/families/{family_id}/members` | Member profiles you can see |
| POST | `/api/v1/families/{family_id}/members` | Add a member profile |
| GET | `/api/v1/families/{family_id}/members/{member_id}` | A member profile (access is audited) |
| PATCH | `/api/v1/families/{family_id}/members/{member_id}` | Edit a member profile |
| DELETE | `/api/v1/families/{family_id}/members/{member_id}` | Remove a member profile |
| GET | `/api/v1/families/{family_id}/memberships` | People with access to this family |
| PATCH | `/api/v1/families/{family_id}/memberships/{membership_id}` | Change a person's role or caregiver assignments |
| DELETE | `/api/v1/families/{family_id}/memberships/{membership_id}` | Remove a person's access to this family |
| GET | `/api/v1/families/{family_id}/audit-events` | Security and access history for this family |
| POST | `/api/v1/families/{family_id}/invitations` | Invite someone by phone number or email |
| GET | `/api/v1/families/{family_id}/invitations` | Invitations sent for this family |
| DELETE | `/api/v1/families/{family_id}/invitations/{invitation_id}` | Cancel a pending invitation |
| GET | `/api/v1/invitations` | Invitations for me |
| POST | `/api/v1/invitations/{invitation_id}/accept` | Join the family |
| POST | `/api/v1/invitations/{invitation_id}/decline` | Decline an invitation |

## Documentation

- Product: [vision](docs/product/PRODUCT_VISION.md) · [design system](docs/product/DESIGN_SYSTEM.md)
- Architecture: [system](docs/architecture/SYSTEM_ARCHITECTURE.md) · [repository](docs/architecture/REPOSITORY_STRUCTURE.md) · [Android](docs/architecture/ANDROID_ARCHITECTURE.md) · [backend](docs/architecture/BACKEND_ARCHITECTURE.md)
- [API conventions](docs/api/API_CONVENTIONS.md) · [Database conventions](docs/database/DATABASE_CONVENTIONS.md)
- [Security and privacy](docs/security/SECURITY_AND_PRIVACY.md) · [Authentication](docs/security/AUTHENTICATION.md) · [Access control](docs/security/ACCESS_CONTROL.md) · [Audit logging](docs/security/AUDIT_LOGGING.md) · [OTP delivery](docs/security/OTP_DELIVERY.md) · [Testing strategy](docs/testing/TESTING_STRATEGY.md)
- [Technology decisions (ADRs)](docs/decisions/TECHNOLOGY_DECISIONS.md) · [Roadmap](docs/IMPLEMENTATION_ROADMAP.md) · [Development workflow](docs/DEVELOPMENT_WORKFLOW.md)

## Privacy

Never put real patient data in this repository, in tests, fixtures, screenshots or issues.
Use synthetic data only. See [SECURITY_AND_PRIVACY.md](docs/security/SECURITY_AND_PRIVACY.md).
