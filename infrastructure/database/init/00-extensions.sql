-- Runs once, when the local PostgreSQL volume is first initialised.
-- Alembic migrations also create required extensions; this makes a fresh local
-- database usable for ad-hoc experiments before migrations have been applied.
CREATE EXTENSION IF NOT EXISTS vector;
