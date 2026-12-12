#!/usr/bin/env bash
# Runs every backend check that CI runs: formatting, lint, types, unit + integration tests.
# Integration tests need the local infrastructure (scripts/dev-up.sh); pass --unit to skip them.
source "$(dirname "$0")/_common.sh"
cd "$REPO_ROOT/backend"

uv sync --frozen
uv run ruff format --check .
uv run ruff check .
uv run mypy

if [[ "${1:-}" == "--unit" ]]; then
  uv run pytest -m "not integration" "${@:2}"
  exit 0
fi

require_env_file
test_url="${MEALTH_TEST_DATABASE_URL:-$(env_value MEALTH_TEST_DATABASE_URL)}"
db_name="${test_url##*/}"
db_name="${db_name%%\?*}"
if [[ ! "$db_name" =~ ^[A-Za-z0-9_]+$ ]]; then
  echo "Unexpected test database name: $db_name" >&2
  exit 1
fi
pg_user="$(env_value POSTGRES_USER)"
pg_db="$(env_value POSTGRES_DB)"
exists="$(compose exec -T postgres psql -U "$pg_user" -d "$pg_db" -tAc "SELECT 1 FROM pg_database WHERE datname = '$db_name'")"
if [[ "$exists" != "1" ]]; then
  compose exec -T postgres psql -U "$pg_user" -d "$pg_db" -c "CREATE DATABASE \"$db_name\""
fi
"$REPO_ROOT/scripts/ensure-app-role.sh" > /dev/null
app_url="${MEALTH_TEST_APP_DATABASE_URL:-$(env_value MEALTH_TEST_APP_DATABASE_URL)}"
MEALTH_TEST_DATABASE_URL="$test_url" MEALTH_TEST_APP_DATABASE_URL="$app_url" uv run pytest "$@"
