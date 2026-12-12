#!/usr/bin/env bash
# Starts local PostgreSQL (pgvector) and S3-compatible storage, waits until healthy,
# and creates the application bucket.
source "$(dirname "$0")/_common.sh"
require_env_file
compose up -d --wait postgres object-storage
compose run --rm object-storage-init
compose ps
