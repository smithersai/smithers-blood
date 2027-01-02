#!/usr/bin/env bash
# Run from the repository root. Invalid manifests must fail before Lean starts.
set -euo pipefail
check="$PWD/verify/check.sh"
fixture="$(mktemp -d "${TMPDIR:-/tmp}/smithers-proof-manifest.XXXXXXXX")"
trap 'rm -rf -- "$fixture"' EXIT
cd "$fixture"
mkdir verify
touch verify/CatalogBudget.lean verify/ProofAudit.lean

reject() {
    printf '%s\n' "$@" > verify/model-counts.tsv
    if output="$(LEAN_BIN=/usr/bin/false bash "$check" 2>&1)"; then
        printf 'Accepted invalid manifest: %s\n' "$*" >&2
        exit 1
    fi
    case "$output" in
        'Invalid proof manifest entry:'*|'Missing or invalid theorem count for '*|'Extra proof manifest entries:'*) ;;
        *) printf 'Unexpected result for %s: %s\n' "$*" "$output" >&2; exit 1 ;;
    esac
}

# -f alone accepts the second spelling on a case-insensitive filesystem.
reject 'CatalogBudget 6' 'catalogbudget 6'
reject 'CatalogBudget 6' 'CatalogBudget 6'
reject 'CatalogBudget 6' 'Extra 1'
reject 'catalogbudget 6'
reject 'CatalogBudget 0'
reject 'CatalogBudget 6' 'ProofAudit 1'
