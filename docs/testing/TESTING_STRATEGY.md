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
| Isolation (with Identity) | `tests/integration/security` | PostgreSQL | For every family-scoped endpoint: another family's IDs → 404 |

Commands:

```bash
scripts/test-backend.sh          # format, lint, mypy, unit + integration (needs scripts/dev-up.sh)
scripts/test-backend.sh --unit   # without infrastructure
```

Integration tests run against a dedicated `mealth_test` database, never the development one.

## Android

| Layer | Location | What it covers |
| --- | --- | --- |
| JVM unit | `app/src/test` | ViewModels with fake repositories (`MainDispatcherRule`); `apiCall` error mapping against `MockWebServer` (success, envelope codes, 401/404, malformed JSON, timeout, connection refused) |
| Instrumented | `app/src/androidTest` | Launch smoke test (fresh install → onboarding) |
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
