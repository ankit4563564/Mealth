#!/usr/bin/env bash
# Stops local infrastructure AND deletes its data volumes (local database and objects).
source "$(dirname "$0")/_common.sh"
require_env_file
if [[ "${1:-}" != "--yes" ]]; then
  read -r -p "This permanently deletes your LOCAL Mealth database and stored objects. Continue? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 1; }
fi
compose down --volumes
