# Offline campaign receipt checks

Run the installed command in any directory. It reads one UTF-8 JSON document from standard input and writes one JSON verdict. The CLI transport limits the entire snapshot to 8 MiB.

```sh
smithers-ci factory evaluate < snapshot.json
```

This command uses the original receipt format. For the Stage 7 draft, choose [the mechanics or release profile](EVALUATION.md). The same end-to-end fixture exercises both profiles and checks that release mode rejects simulated evidence.

The snapshot has two fields. `manifest` is the original manifest as a string. `files` is an array of objects with string fields `path` and `body`. Keep original whitespace and line endings in each body. Encode the original strings once as JSON, without first reformatting their contents. The CLI never opens a path from the input. A malformed or oversized stream returns an incomplete verdict.

To test the complete transport with simulated receipts, run `python3 test/campaign_e2e.py dist/smithers-ci` from the workspace root. The [fixture builder](../../../test/campaign_e2e.py) demonstrates the full envelope, two reviewer records and exact threshold behavior. All repositories and measurements in that example are invented.

From Blood, call [`ci.chain.campaign.evaluate(manifest, files)`](src/campaign.blood) with the original UTF-8 manifest and a `Vec<ci.chain.campaign.Document>`. Each document has a `path` and the original UTF-8 `body`. The evaluator has no filesystem, clock, process or network access.

| Outcome | Exit | Interpretation |
| --- | --- | --- |
| `.Incomplete` | 2 | Missing, contradictory, ambiguous or invalid evidence. Read `missing`. No floor or partial funnel is returned. |
| `.Failed` | 1 | The evidence was complete. At least one of the 14 mandatory floors failed. Read `failed` and `floors`. |
| `.FloorsMet` | 0 | Every arithmetic floor held for this snapshot. **No release authorization is issued.** |

A complete verdict includes each floor's name, observed value, requirement and decision. `funnel.all` and `funnel.sealed` give separate counts for every observed terminal disposition, exclusion, total pins, runnable pins, clean attaches, internal errors, false greens, dirty checkouts and sandbox exceptions. Use `cleanAttach / pins` for the raw rate and `cleanAttach / baselineRunnable` for the adjudicated rate. The latter is undefined with zero runnable pins, which fails the attach floor. Percentages in diagnostics are rounded for display only.

## Supply one authenticated snapshot

Take the full inventory before scoring. Preserve all entries, including failures, unknown filenames and duplicates. Use manifest path strings as logical keys. The host must verify physical file identity and containment before reading anything. A path string grants no access. Keep the following 1,008 files separate from the manifest.

* Two frozen files, `frozen.roster.path` and `frozen.groups.path`. Both SHA-256 values cover the original bytes. The roster projects `index`, `repo` and `sha` from each of 10,000 rows. Other roster metadata and the groups contents are opaque to the scorer.
* One terminal receipt per selected pin under `<evidence>/<index>.json`. Its index, repository and commit must match the frozen row. Only `completed` and `slower` can claim clean attachment. Neither can report an internal error. An excluded row needs a non-runnable baseline and one of `private-secrets`, `paid-saas` or `non-linux`. Every other row requires explicit `exclusion: null` and a runnable baseline. Refused, blocked, timed-out, crashed and incomplete runs stay in the denominator.
* Six reports at `sandboxReceipt`, `audit`, `performance`, `recovery` and the two distinct `reviews` paths. Each names the SHA-256 of `JSON.stringify(pins.map(p => [p.index, p.repo, p.sha, p.stratum, p.sealed]))`. All except the sandbox attestation also name the frozen candidate. See [wire fields](src/campaign_wire.blood).

The sample must contain 100 original pins from indices 1–1,000 and 900 extension pins from 1,001–10,000 in increasing order. The [floor list](src/campaign_floors.blood) fixes the seed at 20270101, requires at least 200 sealed pins, checks clean attachment at 85% of runnable pins and caps internal errors at 2% of all 1,000. Both reported speedup lower bounds must exceed 1.0. The other floors check false greens, checkout writes, per-repository hacks, sandbox isolation, cohort regressions, incident recovery, patch loss and two distinct approving reviewers.

Blood applies conservative input checks beyond the JavaScript scorer. Supply eight distinct named files outside the evidence directory with no extra documents, dot components, backslashes or repeated separators. Use nonnegative integer JSON tokens within JavaScript's safe range for counts. Parsed documents have an 8 MiB limit. Every roster row must have a valid unique index and case-normalized repository, with a 40-character lowercase hexadecimal commit. Each speedup interval must cover 1–1,000 repositories. Diagnostics show the first structural failure or the number of bad pin receipts and up to 20 examples.

## Limits of the evidence

The host must authenticate the frozen candidate, sandbox, independent reviewers and exclusion adjudication. Retain fresh execution records with successful child status and a unique report location for each measurement. A stale or self-authored report can satisfy the arithmetic. In particular, a pin receipt binds the repository and commit only. The version 1 schema carries no run identity or candidate on that receipt.

The evaluator cannot establish blind custody, sampling representativeness, disjoint training data, truth coverage, recovery behavior or the statistical validity of reported intervals. It neither runs tests nor conducts a campaign. Active omission and release decisions require separate evidence.

## Synthetic checks

Run `blood test --guard --engine native packages/ci/chain/src/campaign_tests.blood` from the workspace root. The [tests](src/campaign_tests.blood) generate synthetic repositories and compare frozen bytes, pin bindings and outcome boundaries against the JavaScript `scripts/chain-eval.mjs` evaluator and `test/integration/ChainEval.test.ts` fixture in Smithers CI. The reference script's SHA-256 was `b566d9b8ff39eeeefa709ab3af41364a08628fc2a809b40e7d98344eb739970b`. The Stage 6c contradiction yields exit 2 for 1,000 incomplete rows claiming a clean attach. The same rows reporting no clean attaches yield exit 1. These checks measure evaluator behavior only.
