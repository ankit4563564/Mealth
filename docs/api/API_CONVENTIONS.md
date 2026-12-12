# API Conventions

## Versioning

- Client APIs live under `/api/v{major}` (currently `/api/v1`).
- Additive changes (new endpoints, new optional fields) do not change the version.
  Clients must ignore unknown fields (the Android app's JSON config does).
- Breaking changes require `/api/v2`; the previous version stays available until the
  minimum supported app version no longer uses it.
- Infrastructure probes (`/health/*`) are unversioned and not part of the client contract.

## Current endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/health/live` | none | Liveness probe → `{"status":"alive"}` |
| GET | `/health/ready` | none | Readiness probe → 200 `ready` / 503 `not_ready` with per-dependency `checks` |
| GET | `/api/v1/health` | none | `{"status","service","version","api_version"}` |
| GET | `/docs`, `/openapi.json` | none | Interactive docs (disabled in production) |

Health endpoints expose no user data. Every future endpoint that touches family data
requires authentication (see Security).

## Format

- JSON, UTF-8, `snake_case` field names.
- Timestamps: ISO 8601 with offset, always UTC (`2026-12-12T10:15:00Z`).
- Identifiers: UUID strings.
- Dates without time (e.g. date of birth): `YYYY-MM-DD`.
- Money/quantities: decimal strings with explicit units where precision matters.

## Errors

Every error uses one envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request is invalid.",
    "details": [{"field": "member.name", "message": "String should have at least 1 character", "type": "string_too_short"}],
    "request_id": "4b172f5f8dfe4fc0bffae81366f77d42"
  }
}
```

| HTTP | `code` | When |
| --- | --- | --- |
| 400 | `bad_request` | Malformed request |
| 401 | `unauthenticated` | Missing/expired credentials |
| 403 | `forbidden` | Authenticated, the resource is visible to the caller, but the action is not allowed (e.g. a viewer trying to edit) |
| 404 | `not_found` | Resource doesn't exist **or the caller may not know it exists** |
| 409 | `conflict` / domain code | State conflict, duplicate |
| 422 | `validation_error` | Body/query/path validation failed; `details` lists fields |
| 429 | `rate_limited` | Too many requests |
| 500 | `internal_error` | Unexpected; message is generic |
| 503 | `service_unavailable` | Dependency unavailable |

Rules:

- Validation errors never echo the rejected input (it may contain health data).
- Resources from another family return **404**, not 403, so their existence is not revealed.
- Domain errors use specific codes (e.g. `member_exists`) via `ApiError`.
- Clients key behaviour on `code`, never on `message`.

## Request IDs

Send `X-Request-ID` (1–64 chars of `[A-Za-z0-9._-]`) to correlate logs; otherwise the
server generates one. It is always returned in the `X-Request-ID` response header and in
error bodies.

## Pagination (for upcoming list endpoints)

Cursor-based: `?limit=50&cursor=<opaque>` → `{"items": [...], "next_cursor": "..." | null}`.
Default limit 50, maximum 200. Offsets are not used (unstable under concurrent writes).

## Idempotency (for upcoming mutating endpoints)

Mutations that may be retried by mobile clients (uploads, medication logs) accept an
`Idempotency-Key` header; repeating a request with the same key returns the original result.
