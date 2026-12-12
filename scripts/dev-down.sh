#!/usr/bin/env bash
# Stops local infrastructure. Data volumes are kept.
source "$(dirname "$0")/_common.sh"
require_env_file
compose down
