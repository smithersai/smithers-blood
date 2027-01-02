#!/bin/bash
# Original, reviewed TypeScript functions only. No project modules, model or install.
set -euo pipefail
repo="${1:?Pass the trusted Smithers checkout or - for its archive}"
effect="$(cd "${2:?Pass the installed effect directory}" && pwd -P)"
yaml="$(cd "${3:?Pass the installed yaml directory}" && pwd -P)"
here="$(cd "$(dirname "$0")" && pwd -P)"
pin=ab9230be5db134584945d7306f01fb7b9ed36cc0
scratch="$(mktemp -d "${TMPDIR:-/tmp}/core-reference.XXXXXXXX")"
trap 'rm -rf "$scratch"' EXIT
if [[ "$repo" == "-" ]]; then
  cat > "$scratch/source.tar"
else
  git -C "$repo" archive "$pin" packages/smithers/{agent/registry,flows/{canonical,capability,core,crypto,flow,keys,plan}}/{src,package.json} > "$scratch/source.tar"
fi
cd "$scratch"
test "$(git get-tar-commit-id <source.tar)" = "$pin"
tar -xf source.tar
mkdir -p node_modules/@smthrs
ln -s "$effect" node_modules/effect
ln -s "$yaml" node_modules/yaml
for pkg in "$PWD/packages/smithers/"{agent,flows}/*; do
  ln -s "$pkg" "node_modules/@smthrs/$(basename "$pkg")"
done
bun --no-env-file --no-install -e '
  for (const [name, version] of Object.entries({effect:"4.1.1",yaml:"2.9.1"})) {
    if ((await Bun.file("node_modules/"+name+"/package.json").json()).version !== version)
      throw Error("requires "+name+" "+version)
  }'
cp "$here/registry_reference.ts" .
hash="$(bun --no-env-file --no-install registry_reference.ts "${4:-}")"
echo "$hash"
[[ "$hash" =~ ^[a-f0-9]{64}$ ]]
grep -Fq "\"$hash\"" "$here/../src/registry_tests.blood"
