#!/usr/bin/env bash
set -euo pipefail

proof_dir="$(mktemp -d "${TMPDIR:-/tmp}/smithers-proof-audit.XXXXXXXX")"
trap 'rm -rf -- "$proof_dir"' EXIT
lean_bin="${LEAN_BIN:-lean}"
export LEAN_PATH="$proof_dir${LEAN_PATH:+:$LEAN_PATH}"

"$lean_bin" -DwarningAsError=true --root=verify -o "$proof_dir/ProofAudit.olean" verify/ProofAudit.lean

for model in verify/*.lean; do
    name="${model##*/}"
    if [[ "$name" == ProofAudit.lean ]]; then continue; fi
    replay="$proof_dir/$name"
    {
        printf 'import ProofAudit\n'
        cat "$model"
        printf '\n#audit_local_proofs\n'
    } > "$replay"
    "$lean_bin" -DwarningAsError=true --root="$proof_dir" "$replay"
done

cat > "$proof_dir/Invalid.lean" <<'EOF'
import ProofAudit

axiom outsideAssumption : False
theorem rejectedProof : False := outsideAssumption

#audit_local_proofs
EOF
if unexpected="$("$lean_bin" -DwarningAsError=true --root="$proof_dir" "$proof_dir/Invalid.lean" 2>&1)"; then
    printf '%s\n' 'Proof audit accepted an extra axiom.' >&2
    exit 1
fi
case "$unexpected" in
    *'forbidden proof axioms'*'outsideAssumption'*) ;;
    *) printf '%s\n' "$unexpected" >&2; exit 1 ;;
esac
