# Audit logging (M1)

Table `audit_events`, written through `backend/app/modules/audit/service.py`.

## What is recorded

Sign-in (success and failure), OTP requests and rate limiting, logout, refresh-token reuse,
session revocation, recovery use and code generation, profile updates, family creation,
rename, leave and ownership transfer, profile create/update/delete/view, invitations
(created, revoked, accepted, declined), role and assignment changes, access revocation and
**denied permission checks**.

Each event has: action, outcome, actor user ID, family ID, target type and ID,
request ID, a keyed hash of the client IP, a small JSON `details` object, and a timestamp.

## What is never recorded

OTP codes, tokens, recovery codes, raw phone numbers or emails, IP addresses in clear, names
of family members, and any medical data. `details` only holds identifiers and enum values
(for example `{"role": "caregiver"}`); unit tests assert that recorded events contain no
codes or tokens.

## Tamper resistance

- **Append-only:** triggers reject `UPDATE`, `DELETE` and `TRUNCATE` for every role
  (including the owner, unless they drop the trigger, which is itself visible in DDL logs).
  `mealth_app` has only `SELECT, INSERT`.
- **Hash chain:** a `BEFORE INSERT` trigger (`SECURITY DEFINER`) sets `chain_position`,
  `prev_hash` and `hash = sha256(chain_position ‖ prev_hash ‖ every recorded field)` under a
  transaction advisory lock, so the API cannot choose these values. Any edit or deletion that bypasses
  the triggers breaks the chain.
- **Verification:** `SELECT * FROM mealth_verify_audit_chain()` (owner only) returns the position of the
  first event that does not verify, or `NULL` when the whole chain is intact. Tests tamper with a row as the owner and check that verification
  detects it.
- **Reading:** `GET /families/{id}/audit-events` for owners and admins of that family; RLS
  additionally lets a user see only their own events or those of families they manage.

## Limitations

- The advisory lock serialises audit inserts across the whole database. This is fine at M1
  volumes; at scale, partition the chain (per family or per time window).
- The chain proves integrity inside the database; it does not protect against an attacker
  with owner access who rewrites the entire chain. Periodically exporting the latest
  `entry_hash` to write-once storage (planned for M9) closes that gap.
- No retention policy yet (planned with M9 compliance work).
