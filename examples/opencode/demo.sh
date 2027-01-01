#!/bin/bash
# A self-contained tour of the installed native CLI. No server, remote or
# personal Git configuration is needed. This creates only a disposable repo.
set -euo pipefail
kit=$(cd -P "$(dirname "$0")" && pwd)
binary=${BLOODY_CI:-"$kit/smithers-ci"}
if [ ! -x "$binary" ]; then
  printf 'Set BLOODY_CI to the absolute path of the built smithers-ci binary.\n' >&2
  exit 2
fi
case "$binary" in /*) ;; *) binary="$PWD/$binary" ;; esac
tmp=$(mktemp -d "${TMPDIR:-/tmp}/bloody-smithers.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
cd -P "$tmp"
tmp=$PWD
export HOME="$tmp" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export SMITHERS_CI_STATE_DIR="$tmp/state"
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
mkdir sample
cd sample
git init -q -b main
record() {
  git add -- .
  git -c user.name=Smithers -c user.email=ci@smithers.invalid -c core.hooksPath=/dev/null commit -qm "$1"
}
step() {
  printf '\n'
  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then printf '\033[1;38;2;220;31;58m'; fi
  printf '%s' "$1"
  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then printf '\033[0m'; fi
  printf '\n'
}
run() {
  printf '$ smithers-ci'
  printf ' %s' "$@"
  printf '\n'
  "$binary" "$@"
}
printf '%s\n' '{"name":"sample","scripts":{"test":"bun test"}}' >package.json
printf '%s\n' 'export const sum = (a, b) => a + b' >sum.js
record 'Add the package'
step '1 / 3    Attach a disposable Git checkout'
run attach --history 1 --key start
run inspect
printf '%s\n' 'import { expect, test } from "bun:test"' 'import { sum } from "./sum"' 'test("sum", () => expect(sum(1, 2)).toBe(3))' >sum.test.js
record 'Cover addition'
step '2 / 3    Inspect a new commit'
# The local host has no execution receipt. Only the expected incomplete
# check may continue the tour. Never swallow another command failure.
code=0
run check --unsafe >"$tmp/check" || code=$?
cat "$tmp/check"
if [ "$code" -ne 3 ] || ! grep -Fq 'No speculative tests ran' "$tmp/check"; then
  printf 'Expected an inspection without execution (exit 3), got exit %s.\n' "$code" >&2
  exit 1
fi
run status
step '3 / 3    Replay committed events after restarting the CLI'
run watch --after 0 --once
run detach
printf '\nThis tour inspected a sample project. No repository scripts ran.\n'
if [ -f "$kit/opencode-report.json" ] && [ -d "$kit/codemode" ] && command -v bun >/dev/null; then
  step 'OpenCode #77775    Ask Anomaly Code Mode which files ran'
  "$binary" codemode --report "$kit/opencode-report.json" --code 'return (await tools.ci.selected({})).map(r => r.file)'
fi
