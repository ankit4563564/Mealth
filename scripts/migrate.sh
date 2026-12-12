#!/usr/bin/env bash
# Applies database migrations to the database in MEALTH_DATABASE_URL (.env).
source "$(dirname "$0")/_common.sh"
cd "$REPO_ROOT/backend"
uv run alembic upgrade head
