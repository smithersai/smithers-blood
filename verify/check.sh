#!/usr/bin/env bash
set -euo pipefail

proof_dir="$(mktemp -d "${TMPDIR:-/tmp}/smithers-proof-audit.XXXXXXXX")"
trap 'rm -rf -- "$proof_dir"' EXIT
lean_bin="${LEAN_BIN:-lean}"
export LEAN_PATH="$proof_dir"
version="$("$lean_bin" --version)"
case "$version" in
    *'version 4.35.0,'*) ;;
    *) printf 'Expected Lean 4.35.0, got %s\n' "$version" >&2; exit 1 ;;
esac
lean_prefix="$("$lean_bin" --print-prefix)"
export PATH="$lean_prefix/bin:$PATH"

"$lean_bin" -DwarningAsError=true --root=verify -o "$proof_dir/ProofAudit.olean" verify/ProofAudit.lean

audit_module() {
    local module="$1" count="$2"
    printf 'import ProofAudit\nimport %s\n#audit_proof_module %s %s\n' \
        "$module" "$module" "$count" > "$proof_dir/VerifyModel.lean"
    "$lean_bin" -DwarningAsError=true --root="$proof_dir" "$proof_dir/VerifyModel.lean"
}

while read -r module count; do
    if [[ ! "$module" =~ ^[A-Za-z][A-Za-z0-9]*$ || ! "$count" =~ ^[1-9][0-9]*$ || ! -f "verify/$module.lean" ]]; then
        printf 'Invalid proof manifest entry: %s %s\n' "$module" "$count" >&2
        exit 1
    fi
done < verify/model-counts.tsv

for model in verify/*.lean; do
    name="${model##*/}"
    if [[ "$name" == ProofAudit.lean ]]; then continue; fi
    module="${name%.lean}"
    count="$(awk -v model="$module" '$1 == model { print $2 }' verify/model-counts.tsv)"
    if [[ ! "$count" =~ ^[1-9][0-9]*$ ]]; then
        printf 'Missing or invalid theorem count for %s\n' "$model" >&2
        exit 1
    fi
    "$lean_bin" -DwarningAsError=true --root=verify -o "$proof_dir/$module.olean" "$model"
    audit_module "$module" "$count"
    "$lean_prefix/bin/leanchecker" "$module"
done

printf '%s\n' 'import Std' '' 'axiom outsideAssumption : False' \
    'theorem rejectedProof : False := outsideAssumption' > "$proof_dir/Invalid.lean"
"$lean_bin" -DwarningAsError=true --root="$proof_dir" -o "$proof_dir/Invalid.olean" "$proof_dir/Invalid.lean"
if unexpected="$(audit_module Invalid 1 2>&1)"; then
    printf '%s\n' 'Proof audit accepted an extra axiom.' >&2
    exit 1
fi
case "$unexpected" in
    *'forbidden proof axioms'*'outsideAssumption'*) ;;
    *) printf '%s\n' "$unexpected" >&2; exit 1 ;;
esac

if unexpected="$(audit_module CatalogBudget 1000000 2>&1)"; then
    printf '%s\n' 'Proof audit accepted a mismatched declaration manifest.' >&2
    exit 1
fi
case "$unexpected" in
    *'proof audit expected 1000000 theorems'*) ;;
    *) printf '%s\n' "$unexpected" >&2; exit 1 ;;
esac
