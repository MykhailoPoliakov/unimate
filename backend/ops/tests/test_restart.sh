#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -f -- "$tmp/sudo" "$tmp/compose.log"; rmdir -- "$tmp"' EXIT

printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "$TEST_LOG"\n' > "$tmp/sudo"
chmod +x "$tmp/sudo"
export PATH="$tmp:$PATH"
export TEST_LOG="$tmp/compose.log"

bash "$script_dir/unimate" restart
expected="$(printf '%s\n' docker compose --env-file backend/.env -f backend/docker-compose.yml up -d --force-recreate --no-deps backend)"
test "$(cat "$TEST_LOG")" = "$expected"

rm -f -- "$TEST_LOG"
if bash "$script_dir/unimate" restart db; then
  echo "Expected restart with extra arguments to fail" >&2
  exit 1
fi
test ! -e "$TEST_LOG"
echo "Restart tests passed."
