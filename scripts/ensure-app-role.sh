#!/usr/bin/env bash
# Creates or updates the restricted application database role (POSTGRES_APP_USER)
# with a login password. Safe to run repeatedly. Local development only: in other
# environments the role and its secret are provisioned by infrastructure tooling.
source "$(dirname "$0")/_common.sh"
require_env_file
pg_user="$(env_value POSTGRES_USER)"
pg_db="$(env_value POSTGRES_DB)"
app_user="$(env_value POSTGRES_APP_USER)"
app_password="$(env_value POSTGRES_APP_PASSWORD)"
if [[ ! "$app_user" =~ ^[a-z_][a-z0-9_]*$ ]]; then
  echo "POSTGRES_APP_USER must be a simple lower-case identifier" >&2
  exit 1
fi
# psql variables quote the values (:"name" for identifiers, :'name' for literals).
compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$pg_user" -d "$pg_db" \
  -v app_user="$app_user" -v app_password="$app_password" <<'SQL'
SELECT format('CREATE ROLE %I', :'app_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user') \gexec
ALTER ROLE :"app_user" LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
  PASSWORD :'app_password';
SQL
echo "Application role $app_user is ready."
