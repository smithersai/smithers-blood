#!/usr/bin/env bash
set -euo pipefail
sha=ab9230be5db134584945d7306f01fb7b9ed36cc0
base=packages/smithers/ui
here="$(cd "$(dirname "$0")" && pwd -P)"
root="$(mktemp -d "${TMPDIR:-/tmp}/ui-css-reference.XXXXXXXX")"
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/src" "$root/reference" "$root/packages"
if [[ "$1" = - ]]; then
  cat > "$root/pin.tar"
  test "$(git get-tar-commit-id < "$root/pin.tar")" = "$sha"
else
  git -C "$1" archive "$sha" "$base/ui-css/src" "$base/ui-styleguide/src" > "$root/pin.tar"
fi
tar -xf "$root/pin.tar" --strip-components=3 -C "$root/reference" "$base/ui-css/src" "$base/ui-styleguide/src"
# Replace only workspace resolution in the disposable snapshot.
sed 's|@smthrs/ui-styleguide|../../ui-styleguide/src/index.ts|' "$root/reference/ui-css/src/uiCss.ts" > "$root/temp.ts"
mv "$root/temp.ts" "$root/reference/ui-css/src/uiCss.ts"
for package in ui-css ui-styleguide canonical; do
  mkdir "$root/packages/$package"
  cp -R "$here/../../$package/src" "$here/../../$package/package.blood" "$root/packages/$package/"
done
cp "$here/consumer.blood.in" "$root/src/main.blood"
awk '/^```blood$/{printing=1;next} /^```$/{printing=0} printing' "$here/../README.md" > "$root/src/example.blood"
test -s "$root/src/example.blood"
cp "$here/oracle.mjs" "$root/reference/"
cd "$root"
echo 'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }' > workspace.blood
echo 'Package { name: "sample", caps: [.Stdio], deps: [Dep { name: "ui-css" }] }' > package.blood
blood lint src
blood test --guard --engine native src
blood build sample.main --dev -o "$root/reader"
node "$root/reference/oracle.mjs" "$root/reader"
