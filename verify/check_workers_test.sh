#!/usr/bin/env bash
# Exercise the shell driver without downloading Lean. The real tools run next.
set -euo pipefail
check="$PWD/verify/check.sh"
fixture="$(mktemp -d "${TMPDIR:-/tmp}/smithers-proof-workers.XXXXXXXX")"
trap 'rm -rf -- "$fixture"' EXIT
cd "$fixture"
mkdir verify bin tmp
export fixture TMPDIR="$fixture/tmp" LEAN_BIN="$fixture/bin/lean"
touch verify/{ProofAudit,Alpha,Beta,CatalogBudget}.lean
printf '%s\n' 'Beta 2' 'CatalogBudget 6' 'Alpha 1' > verify/model-counts.tsv

# Record the stages in the real per-model logs. A stage cannot pass if the
# worker skips a predecessor or reads the other worker's importer.
cat > bin/lean <<'STUB'
#!/usr/bin/env bash
set -eu
case "$1" in
    --version) echo 'Lean (version 4.35.0, fixture)'; exit ;;
    --print-prefix) echo "$fixture"; exit ;;
esac
IFS=: read -r dir shared <<< "$LEAN_PATH"
if [[ "$0" == */leanchecker ]]; then
    stage=kernel
    model="$1"
    test -f "$dir/audited"
elif [[ "$3" == -o ]]; then
    model="$(basename "$5" .lean)"
    touch "$4"
    case "$model" in ProofAudit|Invalid) exit 0 ;; esac
    stage=compile
else
    stage=audit
    read -r tag model count < <(tail -1 "$3")
    test "$tag" = '#audit_proof_module'
    test -f "$shared/ProofAudit.olean"
    if [[ "$model" == Invalid ]]; then
        echo 'forbidden proof axioms: outsideAssumption' >&2
        exit 1
    fi
    test -f "$dir/$model.olean"
    if [[ "$count" == 1000000 ]]; then
        echo 'proof audit expected 1000000 theorems' >&2
        exit 1
    fi
    touch "$dir/audited"
fi
test "${dir##*/}" = "$model"
echo "$stage $model"
if [[ "$fail" == "$stage $model" || ("$fail" == both && "$stage" == audit) ]]; then
    echo "failed $stage $model" >&2
    exit 7
fi
if [[ "$stage" == compile && -n "$signal" ]]; then
    # The driver is the only target. Its workers and this executable must
    # both be gone when it exits, independently of terminal job control.
    echo "$PPID $$" > "$fixture/$model.live"
    if [[ "$model" == Alpha ]]; then
        if [[ "$PROOF_JOBS" == 2 ]]; then
            for _ in {1..100}; do
                [[ -s "$fixture/Beta.live" ]] && break
                sleep 0.02
            done
            test -s "$fixture/Beta.live"
        fi
        kill -s "$signal" "$(cat "$fixture/driver")"
    fi
    exec /bin/sleep 5
fi
STUB
chmod +x bin/lean
cp bin/lean bin/leanchecker

export fail='' signal=''
unset PROOF_JOBS
bash "$check" > serial
export PROOF_JOBS=2
bash "$check" > parallel
cmp serial parallel
grep -qx 'Verified 3 models, 9 theorem declarations and both negative controls.' parallel
for model in Alpha Beta CatalogBudget; do grep -qx "kernel $model" parallel; done

for bad in 0 3 ''; do
    if PROOF_JOBS="$bad" bash "$check" > log 2>&1; then exit 1; fi
    grep -q 'PROOF_JOBS must be' log
done
for stage in compile audit kernel; do
    for model in Alpha Beta; do
        if fail="$stage $model" bash "$check" > log 2>&1; then exit 1; fi
        grep -qx "failed $stage $model" log
        if [[ "$model" == Alpha ]]; then other=Beta; else other=Alpha; fi
        grep -qx "kernel $other" log
        if grep -q CatalogBudget log; then exit 1; fi
    done
done

if fail=both bash "$check" > log 2>&1; then exit 1; fi
grep '^failed ' log > failures
printf 'failed audit Alpha\nfailed audit Beta\n' | cmp - failures

# Run in the foreground. Shells started with & can inherit ignored SIGINT.
for PROOF_JOBS in 1 2; do
    for signal in INT TERM; do
        rm -f ./*.live
        status=0
        bash -c 'echo $$ > driver; exec bash "$1"' _ "$check" > log 2>&1 || status=$?
        test -s Alpha.live
        if [[ "$PROOF_JOBS" == 2 ]]; then test -s Beta.live; fi
        for file in ./*.live; do
            read -r worker child < "$file"
            for pid in "$worker" "$child"; do
                if kill -0 "$pid" 2>/dev/null; then
                    echo "$file: PID $pid survived $signal" >&2
                    exit 1
                fi
            done
        done
        if [[ "$signal" == INT ]]; then test "$status" = 130; else test "$status" = 143; fi
        test -z "$(ls -A tmp)"
    done
done
echo 'Proof worker checks passed'
