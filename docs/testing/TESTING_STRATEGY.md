# Testing Strategy

## Principles

- Test behaviour through public interfaces; avoid asserting on implementation details.
- Prefer real dependencies where cheap and deterministic (PostgreSQL in tests); fake only
  at process boundaries (network, AI providers, the device clock).
- Every bug fix comes with a test that fails without the fix.
- Privacy is tested: error bodies and logs must not contain submitted health data.
- CI is the source of truth; a red build blocks merging.

## Backend

| Layer | Location | Needs | What it covers |
| --- | --- | --- | --- |
| Unit | `backend/tests/unit` | nothing | Settings validation, error envelope, request IDs, CORS, docs exposure, readiness logic with simulated failures, worker registry |
| Integration | `backend/tests/integration` (`@pytest.mark.integration`) | PostgreSQL + pgvector (`MEALTH_TEST_DATABASE_URL`) | Migrations down/up + `alembic check` drift, pgvector usable, UTC sessions, `updated_at` trigger, job queue: idempotency, transactional enqueue, concurrent exclusive claims, priority/scheduling, retry/backoff/dead, lease ownership, lease recovery, worker loop |
| API contract (next) | `tests/contract` | — | OpenAPI snapshot diffed in CI to catch breaking changes |
| Auth API (M1) | `tests/integration/test_auth_api.py` | PostgreSQL | OTP request/verify, expiry, attempts, cooldown and rate limits, no codes in responses or audit, refresh rotation and reuse detection, logout, device revocation, recovery |
| Families API (M1) | `tests/integration/test_family_api.py` | PostgreSQL | Two families (Sharma: owner, admin, caregiver, member; Patel: owner, member): every endpoint for cross-family 404s and role 403s, invitations, duplicates, ownership transfer, caregiver scoping, concurrency |
| Row-level security (M1) | `tests/integration/test_rls.py` | PostgreSQL, `MEALTH_TEST_APP_DATABASE_URL` | Direct SQL as `mealth_app`: no rows without context, isolation per table, escalation blocked, pooled-connection context leakage, audit append-only and tamper detection |

Commands:

```bash
scripts/test-backend.sh          # format, lint, mypy, unit + integration (needs scripts/dev-up.sh)
scripts/test-backend.sh --unit   # without infrastructure
```

Integration tests run against a dedicated `mealth_test` database, never the development one.

## Android

| Layer | Location | What it covers |
| --- | --- | --- |
| JVM unit | `app/src/test` | ViewModels with fake repositories (`MainDispatcherRule`); `apiCall` error mapping against `MockWebServer`; encrypted session store; database key lifecycle (create, reuse, invalidation recovery, destroy); token refresh (retry, single refresh under concurrency, reuse → signed out, offline keeps session); sign-in and code-entry ViewModels through real Retrofit (validation, countdown, resend, error mapping) |
| Robolectric UI | `app/src/test/.../VerifyScreenTest.kt` | Code entry screen: countdown vs resend, input reaches the ViewModel |
| JVM end-to-end (opt-in) | `app/src/test/.../e2e` | With `MEALTH_E2E_BASE_URL` and `MEALTH_E2E_OTP_LOG` set: three people sign in against a running API through the app's networking code, share a family, roles enforced, refresh rotation, logout revokes; a document uploads straight to object storage through signed URLs (idempotent retry, duplicate detection, byte-exact download, outsider gets 404). Skipped otherwise. |
| Instrumented | `app/src/androidTest` | Launch smoke test; SQLCipher database file has no plaintext header or content, survives reopen, is wiped with its key (needs a device: not run in CI yet) |
| Next | | Room migration tests from exported schemas; Compose screenshot tests for design-system components; accessibility checks (`isTraversalGroup`, touch-target and contrast checks) |

Commands (require the Android SDK):

```bash
cd android
./gradlew testDebugUnitTest          # JVM unit tests
./gradlew connectedDebugAndroidTest  # device/emulator required
./gradlew lintDebug
../scripts/lint-android.sh           # ktlint
```

## Infrastructure

The CI `stack` job starts the Compose stack, builds the API image, runs migrations from the
image, and requires `/health/ready` and `/api/v1/health` to return 200.

## AI features (from Document Intelligence onward)

- Provider adapters are tested against recorded fixtures, not live APIs.
- Extraction quality is measured on a versioned, consented/synthetic evaluation set with
  per-field precision/recall thresholds tracked over time; regressions block release.
- Ask Mealth is evaluated for groundedness (every claim cites a source) and refusal when
  the answer is not in the records.

## Coverage

Coverage is reported, not gamed. Expected: core business rules and security checks are
fully covered; generated code and simple wiring are not targeted.
