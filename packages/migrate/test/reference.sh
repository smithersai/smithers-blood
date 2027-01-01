#!/usr/bin/env bash
# Offline comparison with the original migration package. A '-' source
# reads the exact uncompressed git archive on stdin for isolated runners.
set -euo pipefail
if [ "$#" -ne 3 ]; then
  printf 'Usage: %s SMITHERS_CHECKOUT EFFECT_PACKAGE TYPESCRIPT_7_PACKAGE\n' "$0" >&2
  exit 2
fi
commit=ab9230be5db134584945d7306f01fb7b9ed36cc0
here="$(cd "$(dirname "$0")" && pwd -P)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/migrate-reference.XXXXXXXX")"
trap 'rm -rf "$tmp"' EXIT
if [ "$1" = "-" ]; then
  tar -xf - -C "$tmp"
else
  git -C "$1" archive "$commit" packages/smithers/migrate/{src,package.json} | tar -xf - -C "$tmp"
fi
mkdir "$tmp/node_modules"
ln -s "$(cd "$2" && pwd -P)" "$tmp/node_modules/effect"
ln -s "$(cd "$3" && pwd -P)" "$tmp/node_modules/typescript-7"
cp "$here"/{catalog,reference}.ts "$tmp/"
cd "$tmp"
node -e '
  const assert = require("node:assert/strict")
  assert.equal(require("./node_modules/effect/package.json").version,"4.1.1")
  assert.equal(require("./node_modules/typescript-7/package.json").version,"7.0.2")
'
node catalog.ts > catalog.blood
cmp "$here/../src/catalog_data.blood" catalog.blood
node reference.ts > results
while read -r name hash size; do
  grep -qF "\"$hash\"" "$here"/../src/*_tests.blood || {
    printf 'Reference mismatch for %s at %s bytes, hash %s\n' "$name" "$size" "$hash" >&2
    exit 1
  }
  printf '%-16s %7d bytes  %s\n' "$name" "$size" "$hash"
done < results
