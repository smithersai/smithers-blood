#!/bin/bash
# Compare the independently generated traces with the native test expectations.
set -euo pipefail
repo="${1:?Supply a trusted Smithers checkout}"
effect="$(cd "${2:?Supply the installed effect 4.1.1 directory}" && pwd -P)"
here="$(cd "$(dirname "$0")" && pwd -P)"
revision=ab9230be5db134584945d7306f01fb7b9ed36cc0
scratch=$(mktemp -d "${TMPDIR:-/tmp}/memory-reference.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
if [[ "$repo" == "-" ]]; then
  # A trusted runner may stream the same prepared git archive on stdin.
  cat > "$scratch/source.tar"
else
  git -C "$repo" archive "$revision" packages/smithers/{agent/memory,flows/{database,patterns,flow,plan,crypto,canonical,capability,core,keys}}/{src,package.json} > "$scratch/source.tar"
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
cp "$here/reference.ts" .
bun --no-install reference.ts > results
test "$(wc -l < results | tr -d ' ')" = 7
while read -r trace size hash; do
  printf '%s %s %s\n' "$trace" "$size" "$hash"
  grep -qF "\"$hash\"" "$here"/../src/*tests.blood
done < results
