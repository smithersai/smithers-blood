# CI factory

Use `ci.factory` to decide which checks can run early, given a trusted history of failing changes. It is a Blood library with no host capabilities. The [wire contract](../api) describes the operational API. The [OpenCode selector](../../../docs/opencode.md) retains its pinned model. A factory simulation cannot alter your branch, certify a release or promote the safe head.

## Replay an early decision

Build `blood build ci.main -o dist/smithers-ci` at the workspace root. Pipe one observation to the executable.

```sh
dist/smithers-ci factory calibrate <<'JSON'
{
  "input": {
    "preferences": {}, "stage": "unsafe", "frontier": [], "psi": 0,
    "modelValid": true, "modelStale": false, "activeIncident": false,
    "killSwitch": false, "stratumCertified": true
  },
  "scores": [
    {"unit":"cli", "rank":1, "upperRiskPpm":2000},
    {"unit":"core", "rank":0, "upperRiskPpm":80000}
  ]
}
JSON
```

Both checks run, in order `core`, `cli`. Look for `calibration_learning` and `supportRequired: 268` in the verdict. The default 99% target needs at least 268 distinct failing changes. A history of 268 changes with every failure caught just clears the one-sided 95% Wilson lower bound. A history with misses can require more evidence.

### What counts as support

Each item in `frontier` looks like `{"change":"commit-id","failedUnitRiskPpm":[1200,4800]}`. Supply the upper risks that were available **before** the outcomes. A failing change counts once, regardless of how often it appears. For each change, compare each row’s highest failed-unit risk and keep the row with the lowest peak. An empty row wins even over a row containing zero and contributes a miss at every positive threshold. Equal peaks keep the first row. The CLI validates every row before this reduction. Direct Blood callers receive zero support and a full run when any row is malformed. IDs are case-sensitive. Each scored unit must appear once.

For example, the two rows `[1200,4800]` and `[2400]` for one change give one observation at 2400 ppm. Repeating that change 268 times still gives one observation. At 99% confidence the verdict reports `support: 1`, `supportRequired: 268` and runs every check.

### When checks may be omitted

Use a separate, earlier calibration split to measure prediction quality. Supply `input.calibration` as an array of predicted failure risks and fresh, attributable outcomes. For example, two samples might be `[{"riskPpm":700000,"failed":true},{"riskPpm":20000,"failed":false}]`. Unit risks and calibration risks use integer parts per million.

The verdict’s `brierSkill` is one minus the model’s mean squared error divided by that of a predictor using the observed failure rate on those same samples. Missing samples, invalid risks or outcomes that never vary give `null`. The model must beat the base rate strictly, even with sufficient Wilson support. The comparison uses exact integers. A small positive improvement may round to zero in the displayed score, so use `omit` for the decision. Without calibration, the default is full work.

The fitter picks the largest positive threshold meeting the target. When omissions are eligible, the early set includes the first ranked unit and every unit at or above that threshold. Rank ties preserve input order. A release, 100% target, kill switch, stale or invalid model, open incident, drift outside 0–0.25, uncertified change type or insufficient evidence runs everything. The host supplies those facts from trusted records. A selected run alone cannot satisfy [verification](../chain/README.md).

The CLI rejects invalid change identities, out-of-range frontier risks, duplicate score IDs, ambiguous JSON keys, invalid UTF-8 and inputs over 8 MiB with exit 2.

## Compose a line in Blood

- [Attach](src/attach.blood) takes up to 100 first-parent commits by default and keeps the predecessor as a boundary. `attach_line` initializes a chain, settings, budget, audit clock, queue and settlement state.
- [Preferences](src/preferences.blood) defines Blood defaults and validates revisioned updates. `FactoryLine.configure` updates settings and cadence together. Public settings expose only whether a private hint exists.
- [Training](src/training.blood) splits completed runs chronologically without splitting timestamps. [Eligibility](src/eligibility.blood) explains the first veto and [calibration](src/calibration.blood) validates replay inputs.
- [Scheduling](src/schedule.blood) plans review and batching. [Budgets](src/budget.blood) track reservations by UTC day. Hosts own actual review, execution, cost measurement and atomic persistence.
- [Audit clock](src/audit_clock.blood) binds a cold audit to a proof, deadline and cadence generation. A failed audit can anchor repair only at an independent, untainted entry strictly before the first occurrence of the audited subject. If history omits the subject, the anchor is `null` and the line remains blocked. [Settlement](src/settlement.blood) decides when to hold and how to reconcile a lost acknowledgement. A host owns verifier identity, remote reads and conditional ref writes.

### Recover an UNRUN decision

Persist the complete [UltraLedger](src/schedule_ledger.blood) atomically with the approved schedule. An UNRUN row records work deferred by the scheduler. It cannot establish a passing check or advance a safe head. A host must authenticate the ledger and the line it came from before use.

The scheduler keeps the original three-field JSON when each candidate has just its integrated tip. Otherwise it adds `membership` entries only for candidates whose ordered commits differ from that singleton. Each entry binds the group ID, PR, integrated tip and exact commit list, including for the last PR. Group IDs, review keys, public group views and the original three fields retain the TypeScript format. Upgrade strict readers before writing extended ledgers. Older readers can reject the new field.

[verified_unrun](src/schedule_membership.blood) checks selected OIDs against unique interior owners. A missing row gives no evidence. A duplicate, a checkpoint alias or a conflicting selected row fails the lookup with `InvalidGroup`. The single-commit lookup `unrun_of` returns `None` on invalid evidence. An old ledger without membership can establish only an interior member’s integrated tip. Recover additional commits from the trusted original approved candidates before relying on those rows. Never infer ownership from the UNRUN rows themselves.

## Verify

```sh
blood test --engine vm packages/ci/factory/src/
blood test --guard --engine native --all-reaching packages/ci/factory/src/
python3 test/factory_e2e.py dist/smithers-ci
```

The installed test uses an exhaustive threshold search and rational mean squared errors. To compare the installed CLI directly against an existing Smithers checkout, run the following commands from the workspace root.

```sh
reference=/path/to/smithers/packages/ci/src
bun --no-install --no-env-file packages/ci/factory/test/compare.ts dist/smithers-ci "$reference"
bun --no-install --no-env-file packages/ci/factory/test/policy_reference.ts "$reference"
```

The first harness compares complete verdicts and selected unit order. The second prints the reference digests used in the [audit](src/audit_clock_tests.blood), [settlement](src/settlement_tests.blood) and [training](src/training_tests.blood) tests. These cover 28 clock transitions, all 8,192 combinations of settlement holds and 64 generated frontiers. Only the test harnesses import TypeScript.

## Show the state of a line

[Projection](src/projection_status.blood) turns the analysis state, queue and latest evidence into public status. Only the matching verified commit can appear as the safe head. A missing classifier signal produces the `missing_signals` explanation and keeps all checks in the plan. A private hint, the classifier's pending vectors and unpublished review data stay out of this view. [Decision views](src/projection_decision.blood) explain holds, full runs, abstentions and approved groups.

[Cache control](src/cache_control.blood) tracks active silence rules and their expiry. A manual action requires the managing grant. A catastrophic signal still reaches triage. The host supplies scope-filtered rules, passes revocation events to `apply_revocations` and persists the resulting ledger and metadata together. A revoked case starts over on the next distinct observation. An earlier ticket cannot close its replacement. Graph-wide invalidation and reconciliation of previously published results remain host responsibilities.

[Projection cases](src/projection_tests.blood) and [cache histories](src/cache_control_tests.blood) cover event order, hit-rate arithmetic, revocation, audit times and the distinction between a decision and a proof.

## Run a command

`commands.execute` accepts a line snapshot, authenticated principal, method, raw request JSON, time and request identifier. A durable host also supplies a globally unique operation ID. The [method table](../api/README.md) determines the grant. A response never includes the private settings record.

New in-memory operations use `op_<scope>_<ordinal>`. The scope takes the first eight hex digits of the canonical digest of `["operation", repo, line]`. Existing operation IDs and host-supplied IDs remain opaque and replay unchanged. The short scope is a display convention. The durable host still has to enforce uniqueness. To regenerate the reference digests and sample IDs, run `bun --no-install packages/ci/factory/test/commands_reference.ts /path/to/smithers/packages/ci` against Smithers `ab9230be`.

The command checks the body and grant before any read or write. A repeated key with the same canonical request returns the saved operation even after settings have changed. The same key with a different body conflicts. A new key must match the current revision. Settings and hint changes publish their public update and operation event together. A dispatch belongs only to the first successful call. For `verify`, the dispatch preserves `speculative` exactly. Reusing that key with a different value or omitting an explicit value conflicts before any worker can run.

When applying a command, persist its returned store before dispatching work. `commands.project` validates the complete event batch. One invalid payload prevents publication of every event and the view change. Use `commands.settle_operation` to publish progress or completion and [local storage](../local) for transactions.

The stored [command comparisons](src/commands_oracle_tests.blood), [write tests](src/commands_tests.blood) and [read tests](src/commands_read_tests.blood) exercise grants, stale revisions, lost responses, paging, cursor expiry and retries.
