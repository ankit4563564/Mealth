# Database Conventions

PostgreSQL 16 with `pgvector` (0.8.x in the local image) is the system of record. Schema
changes are made **only** through Alembic migrations in `backend/migrations/versions/`.

## What exists today

| Object | Purpose |
| --- | --- |
| extension `vector` | Embeddings for semantic search (used from the Document Intelligence milestone). |
| function `mealth_set_updated_at()` | Trigger function keeping `updated_at` correct for every UPDATE, including raw SQL. |
| table `background_jobs` | Durable job queue (see Backend Architecture). |

Business tables (families, members, documents, …) are created by their milestones, following
the conventions below.

## Naming

- Tables: plural `snake_case` (`family_members`). Columns: `snake_case`.
- Foreign keys: `<referenced_singular>_id` (`family_id`, `member_id`).
- Constraint/index names are generated deterministically by `NAMING_CONVENTION` in
  `app/db/base.py`: `pk_<table>`, `fk_<table>_<cols>_<ref>`, `uq_<table>_<cols>`,
  `ix_<table>_<cols>`, `ck_<table>_<name>`.

## Identifiers

- Primary key `id UUID` with default `gen_random_uuid()` (built into PostgreSQL 13+) and an
  application-side `uuid4()` default (`UUIDPrimaryKeyMixin`).
- UUIDs are never derived from personal data and are safe to expose in URLs.
- Natural keys get a separate `UNIQUE` constraint; they are never primary keys.

## Time

- Every timestamp is `timestamptz`, stored and compared in UTC. Each connection sets
  `timezone=UTC`.
- `created_at` / `updated_at` via `TimestampMixin`; every table using it must call
  `attach_updated_at_trigger("<table>")` in its migration.
- Calendar facts without a time (date of birth, prescription date) are `date`, not
  timestamps. A medication schedule stores local wall-clock times plus the member's IANA
  time zone, because "8 am" should stay 8 am across daylight-saving changes.

## Family ownership and access

Mealth's isolation boundary is the **family** (a care circle).

- Every table holding family data has `family_id UUID NOT NULL REFERENCES families(id)`,
  even when it is reachable through another parent. This makes every authorisation filter
  a single indexed predicate and enables row-level security.
- Every query for family data filters by an authorised `family_id` obtained from the
  caller's membership, never from client input alone.
- Composite indexes lead with `family_id` (e.g. `(family_id, member_id, occurred_at DESC)`).
- **Defence in depth (planned):** PostgreSQL row-level security policies keyed on a
  per-transaction setting (`SET LOCAL mealth.family_id = …`), with the application connecting as
  a role that is not the table owner, so a missing filter cannot leak another family's rows.

## Soft deletion

- `SoftDeleteMixin` adds `deleted_at timestamptz NULL` for user-facing records that need an
  undo window or audit (documents, medications, members).
- Queries exclude soft-deleted rows by default. Unique constraints on soft-deletable
  tables are partial: `WHERE deleted_at IS NULL`.
- Soft deletion is **not** erasure. A retention job hard-deletes rows (and their objects)
  after the undo window, and account deletion removes data immediately; see Security.
- Pure join, log or queue tables are hard-deleted.

## Audit metadata

- `AuditMixin`: `created_by_user_id`, `updated_by_user_id` (foreign keys to `users` are added
  in the Identity milestone).
- Security-relevant events (sign-in, sharing grants, document views/downloads, exports,
  deletions) go to an append-only `audit_events` table: who, what, which family, when,
  request ID, outcome — never medical content. Created in the Identity milestone.

## Referential integrity

- Every relationship has a real foreign key. `ON DELETE` is explicit: `CASCADE` for owned
  children (a family's members), `RESTRICT` where deletion must be deliberate.
- Enumerations: `text` + `CHECK` constraint (simple to evolve) rather than PostgreSQL enums.
- Prefer `NOT NULL`; nullable columns must have a reason.

## Indexing

- Index every foreign key used in joins or filters.
- Partial indexes for hot subsets (e.g. `background_jobs` where `status='queued'`).
- Full-text search: generated `tsvector` columns with GIN indexes; language configuration
  chosen per document (`simple` as a safe default for mixed-language content).
- Vectors: `vector(<dim>)` column with an HNSW index (`vector_cosine_ops`) once the
  embedding model (and therefore the dimension) is chosen; the model name and version are
  stored with every embedding so re-embedding is possible.
- `EXPLAIN ANALYZE` new queries on realistic data volumes before release.

## JSON

`jsonb` is for genuinely schemaless data (raw extraction output, provider metadata). Data
that is queried, joined or validated gets real columns.

## Migrations

- One logical change per revision; `alembic check` must report no drift (CI enforces this in
  `test_migrations_downgrade_and_upgrade_cleanly`).
- Every migration has a working `downgrade()` and is tested up and down.
- Zero-downtime pattern: expand (add nullable/new) → deploy → backfill (job) → contract.
- Never edit a migration that has been applied in a shared environment.
- Extensions are created in migrations and are not dropped on downgrade.

## Local databases

- `mealth` — development (migrated by `scripts/run-api.sh` / `scripts/migrate.sh`).
- `mealth_test` — integration tests (created by `scripts/test-backend.sh`; migrated down and
  up by the test session).
