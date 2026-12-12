#!/usr/bin/env bash
# Creates or updates the restricted database roles with login passwords:
#   POSTGRES_APP_USER     the API (acts for a signed-in user)
#   POSTGRES_WORKER_USER  background workers (act for one family per job)
# Safe to run repeatedly. Local development only: in other environments the roles and
# their secrets are provisioned by infrastructure tooling.
source "$(dirname "$0")/_common.sh"
require_env_file
pg_user="$(env_value POSTGRES_USER)"
pg_db="$(env_value POSTGRES_DB)"

ensure_role() {
  local role="$1" password="$2"
  if [[ ! "$role" =~ ^[a-z_][a-z0-9_]*$ ]]; then
    echo "database role names must be simple lower-case identifiers" >&2
    exit 1
  fi
  # psql variables quote the values (:"name" for identifiers, :'name' for literals).
  compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$pg_user" -d "$pg_db" \
    -v role="$role" -v password="$password" <<'SQL'
SELECT format('CREATE ROLE %I', :'role')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
  PASSWORD :'password';
SQL
  echo "Database role $role is ready."
}

ensure_role "$(env_value POSTGRES_APP_USER)" "$(env_value POSTGRES_APP_PASSWORD)"
worker_user="$(env_value POSTGRES_WORKER_USER)"
if [[ -n "$worker_user" ]]; then
  ensure_role "$worker_user" "$(env_value POSTGRES_WORKER_PASSWORD)"
fi
