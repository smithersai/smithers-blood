#!/usr/bin/env bash
set -euo pipefail

# Bash 3.2 on macOS lacks wait -n. Fixed batches make failure reporting
# independent of scheduling, with at most two models active on the runner.
export LC_ALL=C
jobs="${PROOF_JOBS-1}"
case "$jobs" in
    1|2) ;;
    *) printf 'PROOF_JOBS must be 1 or 2\n' >&2; exit 1 ;;
esac

# Validate the whole registry before dispatch. A duplicate gives multiple
# awk results and fails the single positive-integer check below.
entries=0
while read -r module count || [[ -n "$module" || -n "$count" ]]; do
    if [[ ! "$module" =~ ^[A-Za-z][A-Za-z0-9]*$ || ! "$count" =~ ^[1-9][0-9]*$ ||
          "$module" == ProofAudit || ! -f "verify/$module.lean" ]]; then
        printf 'Invalid proof manifest entry: %s %s\n' "$module" "$count" >&2
        exit 1
    fi
    entries=$((entries + 1))
done < verify/model-counts.tsv

size=0
total=0
for model in verify/*.lean; do
    name="${model##*/}"
    if [[ "$name" == ProofAudit.lean ]]; then continue; fi
    module="${name%.lean}"
    count="$(awk -v model="$module" '$1 == model { print $2 }' verify/model-counts.tsv)"
    if [[ ! "$count" =~ ^[1-9][0-9]*$ ]]; then
        printf 'Missing or invalid theorem count for %s\n' "$model" >&2
        exit 1
    fi
    models[size]="$module"
    counts[size]="$count"
    size=$((size + 1))
    total=$((total + count))
done
# On case-insensitive volumes, -f also accepts a second spelling of a
# registered source. Every row must correspond to exactly one model.
if ((entries != size)); then
    printf 'Extra proof manifest entries: %s registrations for %s models\n' "$entries" "$size" >&2
    exit 1
fi

proof_dir="$(mktemp -d "${TMPDIR:-/tmp}/smithers-proof-audit.XXXXXXXX")"
trap 'rm -rf -- "$proof_dir"' EXIT
lean_bin="${LEAN_BIN:-lean}"
common="$proof_dir/shared-audit"
mkdir "$common"
export LEAN_PATH="$common"
version="$("$lean_bin" --version)"
case "$version" in
    *'version 4.35.0,'*) ;;
    *) printf 'Expected Lean 4.35.0, got %s\n' "$version" >&2; exit 1 ;;
esac
lean_prefix="$("$lean_bin" --print-prefix)"
export PATH="$lean_prefix/bin:$PATH"

"$lean_bin" -DwarningAsError=true --root=verify -o "$common/ProofAudit.olean" verify/ProofAudit.lean

audit_module() {
    local module="$1" count="$2" dir="$3"
    printf 'import ProofAudit\nimport %s\n#audit_proof_module %s %s\n' \
        "$module" "$module" "$count" > "$dir/VerifyModel.lean" || return 1
    "$lean_bin" -DwarningAsError=true --root="$dir" "$dir/VerifyModel.lean"
}

# Every model imports only the standard library. Share the audit extension
# read-only, but keep imports, kernel searches and outputs private to a model.
check_model() {
    # Keep the foreground tool in the worker group. A trapped TERM lets
    # Bash reap that tool before exiting, including during a kernel check.
    set +m
    trap 'exit 143' TERM
    local module="$1" count="$2" dir="$proof_dir/$1"
    mkdir "$dir"
    export LEAN_PATH="$dir:$common"
    "$lean_bin" -DwarningAsError=true --root=verify -o "$dir/$module.olean" "verify/$module.lean"
    audit_module "$module" "$count" "$dir"
    "$lean_prefix/bin/leanchecker" "$module"
}

interrupt_batch() {
    trap '' INT TERM
    local pid
    # On Bash 3.2, nounset rejects an empty array after the final wait.
    if (( ${#pids[@]} == 0 )); then exit "$1"; fi
    for pid in "${pids[@]}"; do
        kill -TERM -- "-$pid" 2>/dev/null || :
    done
    for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null || :; done
    exit "$1"
}

for ((first=0; first<size; first+=jobs)); do
    end=$((first + jobs))
    if ((end > size)); then end=$size; fi
    # Start each worker as a process group leader. Defer interruption
    # between fork and recording $! so the cleanup trap knows every group.
    interrupted=0
    trap 'interrupted=130' INT
    trap 'interrupted=143' TERM
    set -m
    pids=()
    for ((i=first; i<end; i++)); do
        check_model "${models[i]}" "${counts[i]}" > "$proof_dir/$i.log" 2>&1 &
        pids[i]=$!
    done
    set +m
    trap 'interrupt_batch 130' INT
    trap 'interrupt_batch 143' TERM
    if ((interrupted)); then interrupt_batch "$interrupted"; fi
    # A bare wait would lose failed statuses. Reap every sibling before
    # printing the logs and leaving the temporary directory.
    failed=0
    for ((i=first; i<end; i++)); do
        if ! wait "${pids[i]}"; then failed=1; fi
        unset "pids[$i]"
    done
    trap - INT TERM
    for ((i=first; i<end; i++)); do cat "$proof_dir/$i.log"; done
    if ((failed)); then exit 1; fi
done

# Both negative controls use the same importer as the models, after all
# workers have finished and the audited CatalogBudget object is available.
export LEAN_PATH="$proof_dir/CatalogBudget:$common"
printf '%s\n' 'import Std' '' 'axiom outsideAssumption : False' \
    'theorem rejectedProof : False := outsideAssumption' > "$common/Invalid.lean"
"$lean_bin" -DwarningAsError=true --root="$common" -o "$common/Invalid.olean" "$common/Invalid.lean"
if unexpected="$(audit_module Invalid 1 "$common" 2>&1)"; then
    printf '%s\n' 'Proof audit accepted an extra axiom.' >&2
    exit 1
fi
case "$unexpected" in
    *'forbidden proof axioms'*'outsideAssumption'*) ;;
    *) printf '%s\n' "$unexpected" >&2; exit 1 ;;
esac

if unexpected="$(audit_module CatalogBudget 1000000 "$common" 2>&1)"; then
    printf '%s\n' 'Proof audit accepted a mismatched declaration manifest.' >&2
    exit 1
fi
case "$unexpected" in
    *'proof audit expected 1000000 theorems'*) ;;
    *) printf '%s\n' "$unexpected" >&2; exit 1 ;;
esac
printf 'Verified %s models, %s theorem declarations and both negative controls.\n' "$size" "$total"
