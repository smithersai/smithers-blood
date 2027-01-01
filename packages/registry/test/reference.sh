#!/bin/bash
# Supply trusted, already-installed test dependencies. Never run the
# application, import a flow from a pack, or install packages here.
set -euo pipefail
repo="${1:?Supply the upstream Smithers checkout}"
effect="$(cd "${2:?Supply the installed effect package directory}" && pwd -P)"
yaml="$(cd "${3:?Supply the installed yaml package directory}" && pwd -P)"
parser="$(cd "${4:?Supply the installed @babel/parser package directory}" && pwd -P)"
here="$(cd "$(dirname "$0")" && pwd -P)"
revision=ab9230be5db134584945d7306f01fb7b9ed36cc0
scratch=$(mktemp -d "${TMPDIR:-/tmp}/registry-reference.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
if [[ "$repo" == "-" ]]; then
  # A trusted runner may also stream the same prepared git archive on stdin.
  cat > "$scratch/source.tar"
else
  git -C "$repo" archive "$revision" \
    packages/smithers/{agent/registry,flows/{canonical,capability,core,crypto,flow,keys,plan}}/{src,package.json} \
    packages/smithers/agent/registry/test/support/VirtualFileSystem.ts > "$scratch/source.tar"
fi
cd "$scratch"
test "$(git get-tar-commit-id <source.tar)" = "$revision"
tar -xf source.tar
mkdir -p node_modules/{@smthrs,@babel}
ln -s "$effect" node_modules/effect
ln -s "$yaml" node_modules/yaml
ln -s "$parser" node_modules/@babel/parser
for folder in "$PWD/packages/smithers/"{agent,flows}/*; do
  ln -s "$folder" "node_modules/@smthrs/$(basename "$folder")"
done
bun --no-install -e '
  for (const [pkg,version] of Object.entries({effect:"4.1.1",yaml:"2.9.1","@babel/parser":"7.29.8"})) {
    if ((await Bun.file("node_modules/"+pkg+"/package.json").json()).version !== version)
      throw Error("requires "+pkg+" "+version)
  }'
cp "$here/reference.ts" .
bun --no-install reference.ts > results
test "$(wc -l < results | tr -d ' ')" = 15
while read -r hash; do
  [[ "$hash" =~ ^[a-f0-9]{64}$ ]]
  grep -qF "\"$hash\"" "$here"/../src/*tests.blood
  printf '%s\n' "$hash"
done < results
