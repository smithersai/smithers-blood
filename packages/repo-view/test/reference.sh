#!/usr/bin/env bash
# Verify the pure reference against pinned source and preinstalled Pierre.
# Use '-' for the checkout to read the exact commit's Git archive on stdin.
set -euo pipefail
if [[ $# -ne 2 ]]; then
  echo "Usage: $0 SMITHERS_CHECKOUT PIERRE_PACKAGE" >&2
  exit 2
fi
commit=ab9230be5db134584945d7306f01fb7b9ed36cc0
here="$(cd "$(dirname "$0")" && pwd -P)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/repo-view.XXXXXXXX")"
trap 'rm -rf "$tmp"' EXIT
if [ "$1" = "-" ]; then
  cat > "$tmp/pinned.tar"
  test "$(git get-tar-commit-id < "$tmp/pinned.tar")" = "$commit"
  tar -xf "$tmp/pinned.tar" -C "$tmp"
else
  git -C "$1" archive "$commit" \
    packages/smithers/ui/repo-view/src/{paths.ts,symbols.ts,linkPolicy.ts,CodeEditor.tsx,PierreDiffView.tsx,CodeFileView.tsx} \
    packages/smithers/ui/src/diff-paginate.ts | tar -xf - -C "$tmp"
fi
ln -s "$(cd "$2" && pwd -P)" "$tmp/pierre"
cp "$here"/{reference,languages}.ts "$tmp/"
cd "$tmp"
node -e '
  const assert = require("node:assert/strict")
  const pkg = require("./pierre/package.json")
  assert.equal(pkg.name,"@pierre/diffs")
  assert.equal(pkg.version,"1.7.3")
'
node languages.ts > extensions.blood
cmp "$here/../src/extensions.blood" extensions.blood
node reference.ts > results
while read -r label hash count; do
  grep -qF "\"$hash\"" "$here"/../src/*_tests.blood || {
    printf 'Reference mismatch for %s at %s bytes, hash %s\n' "$label" "$count" "$hash" >&2
    exit 1
  }
  printf '%-16s %7d bytes  %s\n' "$label" "$count" "$hash"
done < results
test "$(wc -l < results)" -eq 15
