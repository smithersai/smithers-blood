#!/bin/sh
# Usage: sh build.sh /path/to/anomalyco/blood /new/output/directory
set -eu
test "$#" -eq 2 || { echo "usage: $0 BLOOD_REPOSITORY NEW_DIRECTORY" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd -P)
pin=c28f09053cb2fdabfd3bd6ee6aa8222ad3614309
case "$(blood --version)" in
    "blood 0.0.30 "*) ;;
    *) echo 'Requires the Blood 0.0.30 bootstrap compiler on PATH' >&2; exit 1 ;;
esac
git -C "$1" cat-file -e "$pin^{commit}"
mkdir "$2"
out=$(cd "$2" && pwd -P)
mkdir "$out/upstream" "$out/bin"
git -C "$1" archive --format=tar -o "$out/source.tar" "$pin"
tar -xf "$out/source.tar" -C "$out/upstream"
rm "$out/source.tar"
cd "$out/upstream"
sh tools/stage-bootstrap-ws.sh "$out/src"
cd "$out/src"
GIT_CEILING_DIRECTORIES="$out" git apply --no-index --unidiff-zero "$here/blood-0.0.30.patch"
grep -q "pub struct WholeRunCount" compiler/eval/trace.blood
blood build --dev --db "$out/db" blood.drive.main -o "$out/bin/blood"
BLOOD_STD_STORE=0 "$out/bin/blood" build --std-store "$out/bin/std-store"
printf 'Coverage compiler ready in %s/bin\n' "$out"
