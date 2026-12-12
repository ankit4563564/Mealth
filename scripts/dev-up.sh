#!/usr/bin/env bash
# Starts local PostgreSQL (pgvector) and S3-compatible storage, waits until healthy,
# creates the application bucket and the restricted application database role.
source "$(dirname "$0")/_common.sh"
require_env_file
compose up -d --wait postgres object-storage
compose run --rm object-storage-init
"$REPO_ROOT/scripts/ensure-app-role.sh"
compose ps
