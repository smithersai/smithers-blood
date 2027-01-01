#!/bin/bash
# Offline differential against an existing trusted Smithers checkout.
set -euo pipefail
repo="${1:?Supply a trusted Smithers checkout}"
effect="$(cd "${2:?Supply the installed effect package directory}" && pwd -P)"
here="$(cd "$(dirname "$0")" && pwd -P)"
revision=ab9230be5db134584945d7306f01fb7b9ed36cc0
scratch=$(mktemp -d "${TMPDIR:-/tmp}/std-edit-reference.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
if [[ "$repo" == "-" ]]; then
  # An isolated runner may stream the same trusted git archive on stdin.
  cat > "$scratch/source.tar"
else
  git -C "$repo" archive "$revision" packages/smithers/{agent/std,flows/{core,kernel,plan,capability,crypto,canonical,keys}}/{src,package.json} .smithers/flows/coding/filesystem.ts > "$scratch/source.tar"
fi
cd "$scratch"
test "$(git get-tar-commit-id <source.tar)" = "$revision"
tar -xf source.tar
mkdir -p node_modules/@smthrs
ln -s "$effect" node_modules/effect
for folder in "$PWD/packages/smithers/"{agent,flows}/*; do
  ln -s "$folder" "node_modules/@smthrs/$(basename "$folder")"
done
bun --no-install -e 'if ((await Bun.file("node_modules/effect/package.json").json()).version !== "4.1.1") throw Error("requires effect 4.1.1")'
cp "$here/edit_reference.ts" .
bun --no-install edit_reference.ts > results
test "$(wc -l < results | tr -d ' ')" = 7
while read -r label hash; do
  [[ "$hash" =~ ^[a-f0-9]{64}$ ]]
  grep -qF "\"$hash\"" "$here"/../src/*tests.blood
  printf '%s %s\n' "$label" "$hash"
done < results
