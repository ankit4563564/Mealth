# Shared helpers for Mealth scripts. Source this file; do not execute it.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/infrastructure/docker/compose.yaml"
ENV_FILE="$REPO_ROOT/.env"

require_env_file() {
  if [[ ! -f "$ENV_FILE" ]]; then
    echo "No .env found. Create one from the template first:" >&2
    echo "  cp .env.example .env" >&2
    exit 1
  fi
}

compose() {
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

# Reads KEY from .env without executing the file.
env_value() {
  local key="$1"
  grep -E "^${key}=" "$ENV_FILE" | tail -n 1 | cut -d '=' -f 2-
}
