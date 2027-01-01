# Offline SWE-bench reports

`eval-swebench` is a pure Blood 0.0.30 library for comparing supplied run
records. It ports the measurement folds and comparisons in Smithers
`@smthrs/eval-swebench` at `ab9230be5db134584945d7306f01fb7b9ed36cc0`.
Its namespace is `smithers.eval_swebench`. It needs no host capabilities.

No task, code, journal, patch, model, price catalog or service is required.
A recorded verdict is a statement from the caller's grader. This library
cannot tell whether an evaluation took place or what code the grader ran.
All examples and comparisons here use invented data.

## Review a pair of synthetic runs

Within the workspace, add `Dep { name: "eval-swebench" }` to the consuming
package's `deps`. Save the test below under that package's `src/` and run
`blood test --guard --engine native src` there. The test expects both
records to match the supplied pins and the rerun to meet its one-item policy.

```blood
namespace example;

test "review exact supplied bytes and replay the decision" {
    let h1 = r#"{"kind":"header","subject":"old"}"#
    let h2 = r#"{"kind":"header","subject":"new"}"#
    let a = r#"{"kind":"instance","id":"demo","state":"graded","verdict":"resolved","cost":{"usd":0.7,"frames":4},"wallSeconds":9}"#
    let b = r#"{"kind":"instance","id":"demo","state":"graded","verdict":"resolved","cost":{"usd":0.4,"frames":4},"wallSeconds":9}"#
    let old = smithers.eval_swebench.read_ledger("$h1\n$a\n")?
    let fresh = smithers.eval_swebench.read_ledger("$h2\n$b\n")?
    let plan = smithers.eval_swebench.Policy {
        population: ["demo"],
        baseline: smithers.eval_swebench.Pin {
            subject: "old", sha256: "32d5c068177fb5204e1a0d235b131c04c7f6b2e4f8a356c26b5266d529d629c9",
        },
        rerun: smithers.eval_swebench.Pin {
            subject: "new", sha256: "e4d0db4f85f5c2be83f9e659e9b3dc7ea188a8449e6e43758b3ed3b9c0c1b492",
        },
        targets: smithers.eval_swebench.Targets { resolved: 1 },
    }
    let report = smithers.eval_swebench.assess(plan, old, fresh)?
    assert report.decision == .Met && report.comparison.scored_count == 1
    let receipt = std.json.encode(report)
    assert smithers.eval_swebench.verify_assessment(plan, old, fresh, receipt)? == .Met
}
```

Try adding a blank line to one input. Its grades remain unchanged, but
`assess` reports `.Refused` and `.BytesMismatch`. Check the original bytes,
including LF versus CRLF, before trusting a new pin. Independently approve
the population, subjects, digests, exclusions and thresholds. Taking those
values from an untrusted report defeats the check.

## Which API to use

| Function | Result |
| --- | --- |
| `read_ledger(text)` | A sealed projection of append-only JSONL. Inspect `identity()`, `states()`, `attempts()`, `attempt_spend(id)` and `spend_by_instance(id)`. |
| `summarise(ledger, total, exclusions)` | Raw and scored Wilson intervals, evaluator faults, counts, retry spend, token usage and wall-time aggregates from `fullbench-report.mjs`. Supply the planned total. |
| `compare_runs(before, after, exclusions, targets)` | The completed baseline population, paired totals on the same subset, whole baseline, changes, gained and lost IDs, pending items and six criteria from `compare-runs.mjs`. |
| `compare_arms(flows, codex, exclusions)` | Paired grading coverage, exclusions, raw and scored agreement, ungraded items and the provisional superset test from `compare-arms.mjs`. |
| `aggregate_wave(rows, pinned)` | The 21 per-wave aggregate fields, recomputed callouts and stamp agreement from the pure portion of `scorecard.ts`. |
| `assess(policy, before, after)` | A stricter review of a comparison against an independent closed population and input identities. |
| `verify_assessment(policy, before, after, receipt)` | Recompute the result and compare the exact bytes of `std.json.encode(report)`. A mismatch raises `.ReceiptMismatch`. An authentic failed receipt returns `.Failed`. |

Exclusions and targets are optional for diagnostic comparisons. No real
dataset or exclusion IDs ship here. Supply a single `Vec<Exclusion>` for
both sides with an ID, cause and report reference per excluded item.
The default program thresholds require 33 resolutions, at most $15 in
total, at most 120 minutes of summed instance wall time, at most $1 and
20 frames per instance, and no regression. Set a realistic threshold
explicitly for smaller samples. `assess` rejects impossible targets, a
zero resolution threshold, an empty scored set and ambiguous exclusions.

### Counting rules

* An instance becomes terminal at `graded` or `cleaned` with `resolved`,
  `unresolved`, `empty patch` or `eval error`. A new `pulled` row discards
  the prior attempt's state. A `ran` opens a bill. A grade can enrich its
  bill or start a grade-only bill. Replacing an attempt cannot erase its
  spend. `totalUsd` takes precedence over legacy `usd` even if null.
  Unpriced work makes the overall bill unknown. The diagnostic summary
  rounds once to cents while the comparison retains unrounded dollars.
* The summary counts every folded verdict. Its separately named
  `rateExcludingRigFaults` removes evaluator errors. The arm comparison
  counts an empty patch as graded and leaves evaluator errors and missing
  verdicts out of the graded intersection. Arm rows preserve first-seen
  order. Run comparisons order IDs as UTF-16 code units. The wire's path
  labels are content labels of the form `sha256:<hex>`.
* A criterion's `answer()` distinguishes `.Pending` (omitted `met`),
  `.Unknown` (JSON null), `.Missed` and `.Met`. A witnessed regression or
  overrun can settle a criterion immediately. No prefix can prove success.
  Diagnostic comparisons alone have no independent population check.
* Wave inputs are premeasured `WaveRow` records. Their `quality`, `speed`,
  `cost` and optional `baseline` fields accept the scorecard projection.
  A present wall clock wins even at zero. Currency columns round
  independently to four places. The historical totals sum available
  amounts, so inspect `gaps` for missing measurements. The original
  agreement text calls a uniform wave pinned even without a supplied pin.
  Check `stamp_state`, which reports `.Unpinned` in that case.

### Evidence and limits

`Ledger.identity()` covers exact UTF-8 bytes and retains the header subjects,
row and note counts, malformed line numbers, torn tail flag and conflicting
instance stamps. A valid last line needs no newline. Syntax damage leaves
other rows readable. Duplicate JSON keys, invalid IDs, malformed measurements,
unknown row kinds and oversized inputs fail with structured errors. Unlike
the upstream shell scripts, the library never opens a file or assumes a
missing file is empty.

`Policy.identity()` hashes the canonical policy JSON with the prefix
`smithers/eval-swebench/policy/v1\n`. The ID and exclusion lists are sorted
by ID first. The baseline and rerun roles stay distinct. A digest checks
content identity only. It provides no authentication or provenance.

The stricter `assess` result prioritizes ineligible evidence (`.Refused`),
then a demonstrated breach (`.Failed`), missing scored costs, frames or
wall time (`.Unknown`), then work outstanding (`.Pending`). Only a complete,
eligible result can be `.Met`. It checks every session's subject, any
explicit instance stamps, the declared raw population and both byte pins.
Rows before a session, a damaged ledger, conflicting or unwitnessed grades,
ambiguous attempts and scored evaluator errors block acceptance. Excluded
instances must still appear and finish. The ordinary reports remain available
for inspecting partial or older runs.

Limits include 16 MiB per JSONL input, 128 KiB per line, 65,536 lines,
8,192 distinct IDs, 64 levels of nested JSON fields and 512 UTF-8 bytes
per label. Policies also use the canonical package's 2 MiB input bound.
The ledger accepts nonnegative measurements up to 10 billion and individual
prices up to $1 billion. Wave rows cap counters at one billion, individual
prices and seconds at 100 million and supervisor categories at 64.
This package omits extraction, pricing, ETA, repository and image breakdowns,
renderers and operational scripts. There is no persisted store to migrate.

## Offline verification

From the workspace root with Blood 0.0.30, Python 3 and Bun available,
run the following checks. The README example compiles in a temporary
zero-capability consumer. For the differential, `SMITHERS_SOURCE` must
point to an existing Git checkout containing the pinned Smithers revision.

```sh
blood check --all-errors packages/eval-swebench
blood lint packages/eval-swebench
blood test --guard --engine native --all-reaching packages/eval-swebench
blood test --asan --engine native --all-reaching packages/eval-swebench
python3 packages/eval-swebench/test/consumer.py
set -eo pipefail
tmpdir="$(mktemp -d)"
trap 'rm -f "$tmpdir/oracle.ts"; rmdir "$tmpdir"' EXIT
python3 packages/eval-swebench/test/reference.py "$SMITHERS_SOURCE" > "$tmpdir/oracle.ts"
bun --no-install --no-env-file "$tmpdir/oracle.ts" |
  python3 packages/eval-swebench/test/consumer.py --oracle
```

The oracle extracts only the reviewed scoring expressions, links the folds
to in-memory synthetic inputs, and omits the source scripts' entry points.
A separate native consumer compares all fields of both comparisons, the
summary projection, wave totals, callouts and stamp reports. The test also
checks the policy and raw byte identities independently. Temporary inputs
and compiled consumers are removed on exit.
