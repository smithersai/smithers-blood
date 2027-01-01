#!/usr/bin/env bash
# Offline oracle. Read the pinned source and installed dependencies from
# the supplied local paths, without loading any workspace declarations.
set -euo pipefail
if [ "$#" -ne 5 ]; then
  printf 'Usage: %s CHECKOUT TYPESCRIPT_PACKAGE MADGE_PACKAGE TINYGLOBBY_PACKAGE YAML_PACKAGE\n' "$0" >&2
  exit 2
fi
commit=ab9230be5db134584945d7306f01fb7b9ed36cc0
here="$(cd "$(dirname "$0")" && pwd -P)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/repo-targets.XXXXXXXX")"
trap 'rm -rf "$tmp"' EXIT
if [ "$1" = "-" ]; then
  cat > "$tmp/pinned.tar"
  test "$(git get-tar-commit-id < "$tmp/pinned.tar")" = "$commit"
  tar -xf "$tmp/pinned.tar" -C "$tmp"
else
  git -C "$1" archive "$commit" packages/repo-targets/{src,scripts/circular.mjs,scripts/workspace-packages.mjs,package.json} |
    tar -xf - -C "$tmp"
fi
mkdir "$tmp/node_modules"
ln -s "$(cd "$2" && pwd -P)" "$tmp/node_modules/typescript"
ln -s "$(cd "$3" && pwd -P)" "$tmp/node_modules/madge"
ln -s "$(cd "$4" && pwd -P)" "$tmp/node_modules/tinyglobby"
ln -s "$(cd "$5" && pwd -P)" "$tmp/node_modules/yaml"
cp "$here"/{ports,presets,reference,analysis}.ts "$tmp/"
cd "$tmp"
export REPO_TARGETS_ORACLE="$(pwd -P)"
node -e '
  const assert = require("node:assert/strict")
  for (const [name,version] of Object.entries({typescript:"5.9.3",madge:"8.0.0",tinyglobby:"0.2.17",yaml:"2.9.1"})) {
    const pkg = require("./node_modules/"+name+"/package.json")
    assert.equal(pkg.name,name)
    assert.equal(pkg.version,version)
  }
'
node presets.ts > presets.blood
cmp "$here/../src/presets.blood" presets.blood
node analysis.ts > compiler_tests.blood
cmp "$here/../src/compiler_tests.blood" compiler_tests.blood
node reference.ts > results
while read -r name hash count; do
  grep -qF "\"$hash\"" "$here"/../src/*_tests.blood || {
    printf 'Reference mismatch for %s at %s bytes, hash %s\n' "$name" "$count" "$hash" >&2
    exit 1
  }
  printf '%-16s %7d bytes  %s\n' "$name" "$count" "$hash"
done < results
test "$(wc -l < results)" -eq 12
