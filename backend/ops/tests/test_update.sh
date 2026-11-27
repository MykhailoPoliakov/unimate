#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT

mkdir -p "$tmp/bin" "$tmp/source/backend/ops"
cp "$script_dir/unimate" "$tmp/source/backend/ops/unimate"
printf '#!/bin/sh\nprintf "compose\\n" >> "$TEST_LOG"\n' > "$tmp/bin/sudo"
printf '#!/bin/sh\nprintf "{\\"status\\":\\"ok\\"}\\n"\n' > "$tmp/bin/curl"
chmod +x "$tmp/bin/sudo" "$tmp/bin/curl" "$tmp/source/backend/ops/unimate"
export PATH="$tmp/bin:$PATH"
export TEST_LOG="$tmp/compose.log"

git init --quiet --bare "$tmp/origin.git"
git init --quiet -b main "$tmp/source"
git -C "$tmp/source" config user.name "Update test"
git -C "$tmp/source" config user.email "update-test@example.invalid"
echo initial > "$tmp/source/version.txt"
git -C "$tmp/source" add .
git -C "$tmp/source" commit --quiet -m initial
git -C "$tmp/source" remote add origin "$tmp/origin.git"
git -C "$tmp/source" push --quiet -u origin main
git --git-dir="$tmp/origin.git" symbolic-ref HEAD refs/heads/main
git clone --quiet "$tmp/origin.git" "$tmp/deploy"

echo main-update > "$tmp/source/version.txt"
git -C "$tmp/source" commit --quiet -am main-update
git -C "$tmp/source" push --quiet
"$tmp/deploy/backend/ops/unimate" update
test "$(git -C "$tmp/deploy" rev-parse HEAD)" = "$(git -C "$tmp/source" rev-parse HEAD)"

git -C "$tmp/source" switch --quiet -c feature
echo feature > "$tmp/source/version.txt"
git -C "$tmp/source" commit --quiet -am feature
git -C "$tmp/source" push --quiet -u origin feature
"$tmp/deploy/backend/ops/unimate" update -b feature
test "$(git -C "$tmp/deploy" branch --show-current)" = feature
test "$(git -C "$tmp/deploy" rev-parse HEAD)" = "$(git -C "$tmp/source" rev-parse HEAD)"
test "$(git -C "$tmp/deploy" rev-parse --abbrev-ref '@{upstream}')" = origin/feature

echo feature-update > "$tmp/source/version.txt"
git -C "$tmp/source" commit --quiet -am feature-update
git -C "$tmp/source" push --quiet
"$tmp/deploy/backend/ops/unimate" update -b feature
test "$(git -C "$tmp/deploy" rev-parse HEAD)" = "$(git -C "$tmp/source" rev-parse HEAD)"

for args in "-b" "-b -bad" "-b feature extra" "--bad"; do
  # Deliberately split these fixed test cases into arguments.
  if "$tmp/deploy/backend/ops/unimate" update $args; then
    echo "Expected invalid arguments to fail: $args" >&2
    exit 1
  fi
done

builds="$(wc -l < "$TEST_LOG")"
if "$tmp/deploy/backend/ops/unimate" update -b missing; then
  echo "Expected a missing remote branch to fail" >&2
  exit 1
fi
test "$(wc -l < "$TEST_LOG")" = "$builds"

git -C "$tmp/deploy" switch --quiet main
echo uncommitted > "$tmp/deploy/version.txt"
if "$tmp/deploy/backend/ops/unimate" update -b feature; then
  echo "Expected conflicting local changes to prevent switching" >&2
  exit 1
fi
test "$(git -C "$tmp/deploy" branch --show-current)" = main
test "$(cat "$tmp/deploy/version.txt")" = uncommitted
test "$(wc -l < "$TEST_LOG")" = "$builds"
echo main-update > "$tmp/deploy/version.txt"
"$tmp/deploy/backend/ops/unimate" update -b feature

git -C "$tmp/deploy" config user.name "Update test"
git -C "$tmp/deploy" config user.email "update-test@example.invalid"
echo local > "$tmp/deploy/local.txt"
git -C "$tmp/deploy" add local.txt
git -C "$tmp/deploy" commit --quiet -m local
echo remote > "$tmp/source/remote.txt"
git -C "$tmp/source" add remote.txt
git -C "$tmp/source" commit --quiet -m remote
git -C "$tmp/source" push --quiet
before="$(git -C "$tmp/deploy" rev-parse HEAD)"
builds="$(wc -l < "$TEST_LOG")"
if "$tmp/deploy/backend/ops/unimate" update -b feature; then
  echo "Expected divergent branch to fail" >&2
  exit 1
fi
test "$(git -C "$tmp/deploy" rev-parse HEAD)" = "$before"
test "$(wc -l < "$TEST_LOG")" = "$builds"

echo "Update tests passed."
