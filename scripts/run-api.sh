#!/usr/bin/env bash
# Runs the API locally with auto-reload on http://127.0.0.1:8000 (docs at /docs).
source "$(dirname "$0")/_common.sh"
require_env_file
cd "$REPO_ROOT/backend"
uv run alembic upgrade head
exec uv run uvicorn app.main:create_app --factory --reload --host 127.0.0.1 --port "${MEALTH_API_PORT:-8000}"
