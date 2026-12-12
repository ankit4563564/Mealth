# Access control: families, roles and row-level security (M1)

Two independent barriers protect family data:

1. **API authorisation**: every family endpoint resolves the caller's membership from the
   database (`get_family_access`) and checks a permission from one table
   (`backend/app/modules/families/permissions.py`). A family ID from the client is never
   trusted: an unknown family, or one the caller does not belong to, returns
   `404 family_not_found` (existence is not revealed); a member without the permission gets
   `403 permission_denied`, which is audit-logged.
2. **PostgreSQL row-level security**: even a bug in the API that forgot a check cannot read
   or change another family's rows, because the database itself filters by the signed-in
   user's memberships.

## Roles

| Permission | Owner | Admin | Caregiver | Member |
|---|:-:|:-:|:-:|:-:|
| See the family and its profiles | ✓ | ✓ | assigned profiles only | ✓ |
| Rename the family | ✓ | ✓ | | |
| Add / edit / remove profiles (`members.manage`) | ✓ | ✓ | | |
| Invite people, cancel invitations | ✓ | ✓ | | |
| Change roles, assignments, revoke access (`access.manage`) | ✓ (admin, caregiver, member) | ✓ (caregiver, member) | | |
| Transfer ownership | ✓ | | | |
| Read the family audit log | ✓ | ✓ | | |
| Records: read / upload / edit (M2) | ✓ | ✓ | assigned profiles only | ✓ |
| Records: delete / share (M2) | ✓ | ✓ | | |

Rules enforced in both the API and the database:

- Exactly one owner. Nobody is invited or promoted to owner; ownership moves only through
  `POST /families/{id}/transfer-ownership` by the current owner (to an existing active
  member), done atomically by `mealth_transfer_family_ownership` (old owner becomes admin).
- The owner cannot leave or be removed; they transfer ownership first.
- Admins manage only caregivers and members, never other admins or the owner.
- One active membership per (family, user) (unique partial index), so duplicates are
  impossible even under concurrent invitation accepts.
- Optimistic concurrency on profiles (`version`): a stale edit returns `409`.
- Switching the active family (`PUT /users/me/active-family`) is accepted only for a family
  the caller belongs to.

## Row-level security design

- The API connects as **`mealth_app`**: `NOSUPERUSER NOBYPASSRLS`, owns no tables, and has
  column-level `UPDATE` grants only on columns the API may change. Migrations run as the owner
  role (`MEALTH_MIGRATION_DATABASE_URL`). At startup and in `/health/ready` the API refuses to
  run as a superuser, a `BYPASSRLS` role or a table owner (`database_require_restricted_role`,
  which deployed environments cannot turn off).
- **Transaction-scoped context:** after authentication the API stores the user ID in the
  SQLAlchemy session; an `after_begin` hook runs
  `set_config('mealth.user_id', <uuid>, true)` at the start of **every** transaction. The
  `true` makes it local to the transaction, so a pooled connection never carries one
  request's identity into the next (verified by a test that reuses a single pooled
  connection across users).
- **Restrictive policies:** every family table has a `RESTRICTIVE` policy requiring the
  context to be set; without it every query sees zero rows and every write fails, whatever
  the permissive policies say.
- **Permissive policies** mirror the role table above using `SECURITY DEFINER` helper
  functions (`mealth_family_role`, `mealth_is_assigned_caregiver`, …) with a pinned
  `search_path` and `EXECUTE` revoked from `PUBLIC`.
- Membership inserts are only possible for the creator bootstrapping a new family as owner,
  or for a user holding a matching pending invitation for that exact role.

Tables under RLS: `families`, `family_memberships`, `family_members`,
`caregiver_assignments`, `family_invitations`, `audit_events`.

**Not under RLS (by design, documented limitation):** the authentication tables (`users`,
`user_identities`, `otp_challenges`, `auth_rate_events`, `auth_sessions`, `refresh_tokens`,
`recovery_codes`). They must be read before anyone is authenticated (sign-in, token refresh).
They hold no family or medical data; secrets in them are stored only as keyed hashes; access is
limited to the auth module. Medical tables in M2 will be under RLS from their first migration.

## Tests

`backend/tests/integration/test_rls.py` connects **directly** as `mealth_app` and checks:
no rows without context, cross-family isolation for every table, caregiver scoping,
forbidden role escalation and owner insertion, no leakage across a reused pooled connection,
that `mealth_app` cannot disable RLS or alter policies, and audit immutability.
`test_family_api.py` uses two families (Sharma: owner, admin, caregiver, member; Patel: owner,
member) and checks every endpoint for cross-family `404`s and role-based `403`s.
