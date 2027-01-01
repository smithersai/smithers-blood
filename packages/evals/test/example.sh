#!/bin/bash
# Compile a separate consumer against the public packages using local sources.
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d "${TMPDIR:-/tmp}/eval-consumer.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
cd "$work"
printf '%s\n' 'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }' > workspace.blood
for package in evals scorers canonical crypto; do
    mkdir -p "packages/$package"
    cp -R "$here/../$package/src" "$here/../$package/package.blood" "packages/$package/"
done
mkdir src
cp "$here/example/main.blood.in" src/main.blood
cat > package.blood <<'EOF'
Package {
    name: "offline-eval"
    entry: "offline_evaluation.main"
    caps: [.Env, .Scheduler, .Stdio]
    deps: [Dep { name: "evals" }, Dep { name: "scorers" }]
}
EOF
blood lint src
blood build --offline -o offline-eval
check() {
    code=0
    summary="$(./offline-eval "$1" 2>&1)" || code=$?
    printf '%s (%s) %s\n' "$1" "$code" "$summary"
    test "$code" = "$2"
    case "$summary" in "$3"*) ;; *) exit 1 ;; esac
}
check pass 0 "passed"
check regress 1 "failed: min_below_threshold"
check missing 5 "inconclusive:"
check typo 2 "usage:"
