#!/usr/bin/env bash
# Read the pinned sources and their dependencies from local paths only.
set -euo pipefail
if [ "$#" -ne 3 ]; then
  printf 'Usage: %s SMITHERS_CHECKOUT ZOD_PACKAGE STRING_WIDTH_PACKAGE\n' "$0" >&2
  exit 2
fi
commit=ab9230be5db134584945d7306f01fb7b9ed36cc0
here="$(cd "$(dirname "$0")" && pwd -P)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/rpc-reference.XXXXXXXX")"
trap 'rm -rf "$tmp"' EXIT
if [ "$1" = "-" ]; then
  cat > "$tmp/pinned.tar"
  test "$(git get-tar-commit-id < "$tmp/pinned.tar")" = "$commit"
  tar -xf "$tmp/pinned.tar" -C "$tmp"
else
  git -C "$1" archive "$commit" packages/rpc/{src,package.json} | tar -xf - -C "$tmp"
fi
mkdir "$tmp/node_modules"
ln -s "$(cd "$2" && pwd -P)" "$tmp/node_modules/zod"
ln -s "$(cd "$3" && pwd -P)" "$tmp/node_modules/string-width"
cp "$here"/{schemas,failures,reference}.ts "$tmp/"
cd "$tmp"
node -e '
  const assert = require("node:assert/strict")
  assert.equal(require("./node_modules/zod/package.json").version,"4.6.7")
  assert.equal(require("./node_modules/string-width/package.json").version,"9.0.0")
'
node schemas.ts > schemas.blood
cmp "$here/../src/schema_samples_tests.blood" schemas.blood
node failures.ts > failures.blood
cmp "$here/../src/failure_codes.blood" failures.blood
node reference.ts > results
while read -r name hash count; do
  grep -qF "\"$hash\"" "$here"/../src/*_tests.blood || {
    printf 'Reference mismatch for %s at %s cases, hash %s\n' "$name" "$count" "$hash" >&2
    exit 1
  }
  printf '%-16s %7d cases  %s\n' "$name" "$count" "$hash"
done < results
test "$(wc -l < results)" -eq 8
