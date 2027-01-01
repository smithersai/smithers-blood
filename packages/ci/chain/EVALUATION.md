# Offline evaluation profiles

`smithers-ci factory evaluate` checks a complete UTF-8 snapshot on standard input. It does not run a campaign or read a path named in a snapshot. The two optional profiles implement the [Stage 7 at 1737ced2](https://github.com/smithersai/smithers/tree/1737ced2cff41827520e37a5a20c4cef7bb518ce/packages/ci) evaluator rules. Each invocation writes one JSON verdict.

| Command | Input rules |
| --- | --- |
| `smithers-ci factory evaluate` | Original [campaign schema](CAMPAIGN.md). Additional Stage 7 fields remain unknown and cause refusal. |
| `smithers-ci factory evaluate --profile mechanics` | Admits explicitly simulated documents for checking the arithmetic and format. Checks any supplied sandbox evidence digest. |
| `smithers-ci factory evaluate --profile release` | Requires an explicit `simulated: false` and a matching `evidence` digest on the sandbox attestation. Refuses every receipt marked `simulated: true`. |

The gate checks assertions in the supplied bytes. A positive result **does not prove that real execution took place and does not authorize a release**. Before relying on a result, the host must authenticate the candidate, measurements, custody of blind rows, sandbox, independent reviewers and the snapshot itself. A self-authored sandbox document can lie about its origin. No external service is contacted to verify it.

## Snapshot and decision

Use the existing envelope with a string `manifest` and a `files` array. Each document has exactly `path` and `body`, both strings. Keep the original bytes of each UTF-8 body, including newline style and trailing whitespace. The limit on the complete encoded CLI input is 8 MiB. Supply all 1,008 documents, including every terminal disposition. Do not prefilter failed, blocked or excluded rows. The CLI keeps file names as logical keys and checks the exact inventory.

The optional `simulated` field must be a JSON boolean on each pin receipt, sandbox attestation, hack audit, paired performance report, incident recovery report or independent review. The sandbox alone may additionally carry `evidence`, a 64-character lowercase SHA-256 digest. Explicit JSON nulls, duplicate members including escaped aliases, and unknown fields fail decoding. These fields do not extend the frozen manifest or the per-pin sandbox descriptor.

The `pins` binding still includes the ordered index, repository, commit, stratum and sealed flag. The sandbox `evidence` binding covers each terminal receipt itself. In **manifest order**, concatenate a decimal pin index, one ASCII space and the lowercase SHA-256 of the original bytes of its terminal receipt. Join these records with a single LF and no trailing LF, then take the lowercase SHA-256 of the resulting UTF-8 bytes. Reordering `files` does not affect the digest. Rewriting a receipt, even with equivalent JSON, changes it.

| Exit | Outcome | Meaning |
| --- | --- | --- |
| 2 | `incomplete` | Missing, ambiguous or contradictory evidence, broken binding or an inadmissible simulation. The result has no floor scores or partial funnel. |
| 1 | `failed` | Evidence was complete and at least one of the 14 mandatory floors failed. All floors are present. |
| 0 | `floors_met` | Every mandatory floor was scored and held under the chosen rules. |

Use the same verdict keys as the original command. `floors[].value` remains a display string. `funnel.all` and `funnel.sealed` preserve the full denominators and counts. A complete profiled result uses the upstream evaluator's decimal display for bounds and percentages. Arithmetic thresholds operate on the counts or unrounded bounds. The ordered [floor list](src/campaign_floors.blood) fixes the seed, holdout minimum, safety, isolation, attachment, performance, recovery and two-review requirements.

Both profiles use [contextual Unicode lowercase](../../canonical/CASE.md) for roster and reviewer identities. The original flagless command retains its earlier comparison rules.

The Blood implementation keeps the [stricter snapshot checks](CAMPAIGN.md), including valid unique roster rows, safe unsigned integer tokens, eight distinct named documents and at most 1,000 paired repositories. It returns the first structural or report failure, or the count and first 20 bad terminal receipts. Unsafe field names are redacted. Complete release refusals include all simulated document classes in the upstream order. Diagnostics may omit a raw filesystem path or repository name. Neither profile writes a receipt to disk.

## Blood API

Depend on `ci.chain` with zero capabilities. The following two examples are compiled as a separate consumer. The pure `ci.chain.evaluation` functions default to `.Release`. The older `ci.chain.campaign` entry points retain the unprofiled defaults.

```blood
test "invalid snapshots fail closed in both profiles" {
    let files: Vec<ci.chain.campaign.Document> = []
    let verdict = ci.chain.evaluation.evaluate("{}", files)
    assert verdict.exit == 2 && verdict.outcome == .Incomplete
    assert verdict.floors.is_empty() && verdict.funnel.is_none()
    let envelope = r#"{"manifest":"{}","files":[]}"#
    assert ci.chain.evaluation.evaluate_json(envelope, .Mechanics).exit == 2
}
```

For a test suite, `verdict_of` counts passed cases, keeps skipped cases as missing evidence and gives a failed assertion or runner failure precedence over gaps. `combined_exit` applies that precedence across suites. `tap_verdict` parses top-level Node TAP cases and checks the process status, plan and summary counts. `vitest_verdict` accepts the process status, optional fresh JSON report, case-name substring and optional directory prefix. Every reported file must have passed, including files without assertions. These adapters do not launch runners. The host must pair each report with its actual invocation, expected files and exit status.

```blood
test "mechanics can inspect a simulated test without claiming a release pass" {
    let tap = "ok 1 - P10 [simulated] recorder\n1..1\n# tests 1\n# pass 1\n"
    let result = ci.chain.evaluation.tap_verdict(0, tap, "node:example")
    assert result.judge(.Mechanics).exit == 0
    assert result.judge().exit == 2
    let absent = ci.chain.evaluation.vitest_verdict(1, .None, "P10")
    assert absent.judge().exit == 1 && !absent.missing.is_empty()
}
```

## Verification

Use Blood 0.0.30 and an AddressSanitizer-capable compiler. From the workspace root, run

```sh
blood --frozen check --all-errors packages/ci/chain/src/{campaign*,eval_*}.blood
blood --frozen lint packages/ci/chain/src/{campaign*,eval_*}.blood packages/ci/src/campaign_command.blood
blood --frozen test --guard --engine native packages/ci/chain/src/{campaign*,eval_*}.blood
blood --frozen test --asan --engine native packages/ci/chain/src/{campaign*,eval_*}.blood
python3 packages/ci/chain/test/eval_consumer.py
mkdir -p dist
blood --frozen build --dev ci.main -o dist/smithers-ci
python3 test/campaign_e2e.py dist/smithers-ci
```

The optional Node 26 comparison needs the reviewed local Stage 7 files. Supply trusted paths to the script and suite. The checker verifies their SHA-256 identities before importing the script, constructs temporary synthetic files and removes them. It exercises the pure and filesystem-based **offline scoring functions only**, with no test runner, real repositories or external evidence. The branch claiming a real sandbox is an invented record used solely to test validation. No positive receipt is retained.

```sh
node packages/ci/chain/test/eval_reference.mjs \
  "$SMITHERS/packages/ci/scripts/chain-eval.mjs" "$SMITHERS/packages/ci/test/integration/ChainEval.test.ts" dist/smithers-ci
```

The comparison normalizes Blood's existing display strings and detailed funnel to the upstream evaluator's format. It checks 53 synthetic outcomes, including all 14 individually failing floors. Pinned fixtures also cover 64 case judgments, 48 TAP streams, 12 Vitest reports, the ordered floor list and exact terminal bytes.

| Pinned file | SHA-256 |
| --- | --- |
| `packages/ci/scripts/chain-eval.mjs` | `83f9ab9ad52d26e971402ac79c2e469701591521ffa18a486afd630f13bcab81` |
| `packages/ci/test/integration/ChainEval.test.ts` | `9aa8320720ddb8b74a23e1b95bc74234df98228108870fc94daaa2718ce56ef8` |
