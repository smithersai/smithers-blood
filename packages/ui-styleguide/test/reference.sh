#!/usr/bin/env bash
# Usage: bash packages/ui-styleguide/test/reference.sh path/to/smithers
set -euo pipefail
sha=ab9230be5db134584945d7306f01fb7b9ed36cc0
src=packages/smithers/ui/ui-styleguide
here="$(cd "$(dirname "$0")" && pwd -P)"
root="$(mktemp -d "${TMPDIR:-/tmp}/style-reference.XXXXXXXX")"
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/src" "$root/reference" "$root/style"
if [[ "$1" = - ]]; then
  cat > "$root/pin.tar"
  test "$(git get-tar-commit-id < "$root/pin.tar")" = "$sha"
else
  git -C "$1" archive "$sha" "$src/src" "$src/tests/paintedPairs.ts" > "$root/pin.tar"
fi
tar -xf "$root/pin.tar" --strip-components=4 -C "$root/reference" "$src/src" "$src/tests/paintedPairs.ts"
cp -R "$here/../src" "$here/../package.blood" "$root/style/"
cp "$here/consumer.blood.in" "$root/src/main.blood"
awk '/^```blood$/{printing=1;next} /^```$/{printing=0} printing' "$here/../README.md" > "$root/src/example.blood"
test -s "$root/src/example.blood"
cp "$here/oracle.mjs" "$root/reference/"
cd "$root"
echo 'Workspace { members: [".", "style"], toolchain: "0.0.30" }' > workspace.blood
echo 'Package { name: "sample", caps: [.Stdio], deps: [Dep { name: "ui-styleguide" }] }' > package.blood
blood lint src
blood test --guard --engine native src
blood build sample.main --dev -o "$root/reader"
node "$root/reference/oracle.mjs" "$root/reader"
