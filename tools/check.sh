#!/usr/bin/env bash
# The whole check in one command; CI and the pre-push hook run the same. Its parts run in parallel.
# Needs JDK 17 and the Android SDK (ANDROID_HOME, default ~/Android/Sdk). gitleaks, shellcheck and actionlint run when
# they are installed, else the check says so. CI always runs gitleaks.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
# In a git hook these variables name this repository; the tests make their own.
# shellcheck disable=SC2046 # one word per variable
unset $(git rev-parse --local-env-vars)

outputs_directory=$(mktemp -d)
trap 'rm -rf "$outputs_directory"' EXIT
declare -A part_process_ids

start() { # <name> <command...>
  local name=$1
  shift
  "$@" > "$outputs_directory/$name" 2>&1 &
  part_process_ids[$name]=$!
}
start_if_installed() {
  if command -v "$1" > /dev/null; then start "$1" "$@"; else echo "skipped: $1 is not installed"; fi
}

start public-tree tools/check_public.py
start public-commits tools/check_public.py --range HEAD
start_if_installed gitleaks detect --redact --no-banner
start_if_installed shellcheck tools/*.sh .githooks/*
# actionlint 1.7.12 does not know these two fields of GitHub yet.
start_if_installed actionlint -ignore 'property "workflow_(repository|sha)" is not defined'
for test_file in tests/test_*.py; do
  start "$(basename "$test_file" .py)" python3 -m unittest "$test_file"
done

failed=0
for name in "${!part_process_ids[@]}"; do
  if wait "${part_process_ids[$name]}"; then
    echo "ok: $name"
  else
    failed=1
    echo "FAILED: $name"
    cat "$outputs_directory/$name"
  fi
done
if [ "$failed" = 0 ]; then echo "OK"; else echo "ERROR: see the parts above"; fi
exit "$failed"
