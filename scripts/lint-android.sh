#!/usr/bin/env bash
# Checks Kotlin formatting with the pinned ktlint CLI (downloaded once into .tools/).
source "$(dirname "$0")/_common.sh"
KTLINT_VERSION="1.5.0"
tool="$REPO_ROOT/.tools/ktlint-$KTLINT_VERSION"
if [[ ! -x "$tool" ]]; then
  mkdir -p "$REPO_ROOT/.tools"
  curl -fsSL -o "$tool" "https://github.com/pinterest/ktlint/releases/download/${KTLINT_VERSION}/ktlint"
  chmod +x "$tool"
fi
cd "$REPO_ROOT/android"
"$tool" "app/src/**/*.kt" "*.kts" "app/*.kts" "$@"
