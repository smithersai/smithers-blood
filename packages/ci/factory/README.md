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

Each item in `frontier` has the shape `{"change":"commit-id","failedUnitRiskPpm":[1200,4800]}`. Supply the upper risk scores that were available **before** the outcomes. Each failing change contributes one observation, even when many units failed. An empty list of risks contributes a miss at every positive threshold. Scores use integer parts per million. Unit and change IDs are unique, case-sensitive strings. The CLI rejects ambiguous keys, invalid UTF-8 and inputs over 8 MiB with exit 2.

The fitter picks the largest positive threshold meeting the target. It keeps the first ranked unit and every unit at or above that threshold. Ties preserve input order. A release, 100% target, kill switch, stale or invalid model, open incident, drift outside 0–0.25, uncertified change type or insufficient evidence runs everything. The host must supply those facts from trusted records. A selected run alone cannot satisfy [verification](../chain/README.md).

## Compose a line in Blood

- [Attach](src/attach.blood) takes up to 100 first-parent commits by default and keeps the predecessor as a boundary. `attach_line` initializes a chain, settings, budget, audit clock, queue and settlement state.
- [Preferences](src/preferences.blood) defines Blood defaults and validates revisioned updates. `FactoryLine.configure` updates settings and cadence together. Public settings expose only whether a private hint exists.
- [Training](src/training.blood) splits completed runs chronologically without splitting timestamps. [Eligibility](src/eligibility.blood) explains the first veto and [calibration](src/calibration.blood) validates replay inputs.
- [Scheduling](src/schedule.blood) plans review and batching. [Budgets](src/budget.blood) track reservations by UTC day. Hosts own actual review, execution, cost measurement and atomic persistence.
- [Audit clock](src/audit_clock.blood) binds a cold audit to a proof, deadline and cadence generation. [Settlement](src/settlement.blood) decides when to hold and how to reconcile a lost acknowledgement. A host owns verifier identity, remote reads and conditional ref writes.

## Verify

```sh
blood test --engine vm packages/ci/factory/src/
blood test --guard --engine native --all-reaching packages/ci/factory/src/
python3 test/factory_e2e.py dist/smithers-ci
```

The installed test uses an independent exhaustive threshold search. If you also have the Smithers factory sources, compare both implementations with `bun --no-install --no-env-file packages/ci/factory/test/compare.ts dist/smithers-ci /path/to/smithers/packages/ci/src`. The comparison imports the reference functions only during this test.

## Show the state of a line

[Projection](src/projection_status.blood) turns the analysis state, queue and latest evidence into public status. Only the matching verified commit can appear as the safe head. A missing classifier signal produces the `missing_signals` explanation and keeps all checks in the plan. A private hint, the classifier's pending vectors and unpublished review data stay out of this view. [Decision views](src/projection_decision.blood) explain holds, full runs, abstentions and approved groups.

[Cache control](src/cache_control.blood) tracks active silence rules and their expiry. A manual action requires the managing grant. A catastrophic signal still reaches triage. The host supplies scope-filtered rules, passes revocation events to `apply_revocations` and persists the resulting ledger and metadata together. A revoked case starts over on the next distinct observation. An earlier ticket cannot close its replacement. Graph-wide invalidation and reconciliation of previously published results remain host responsibilities.

[Projection cases](src/projection_tests.blood) and [cache histories](src/cache_control_tests.blood) cover event order, hit-rate arithmetic, revocation, audit times and the distinction between a decision and a proof.

## Run a command

`commands.execute` accepts a line snapshot, authenticated principal, method, raw request JSON, time and request identifier. A durable host also supplies a globally unique operation ID. The [method table](../api/README.md) determines the grant. A response never includes the private settings record.

The command checks the body and grant before any read or write. A repeated key with the same canonical request returns the saved operation even after settings have changed. The same key with a different body conflicts. A new key must match the current revision. Settings and hint changes publish their public update and operation event together. A dispatch belongs only to the first successful call.

When applying a command, persist its returned store before dispatching work. `commands.project` validates the complete event batch. One invalid payload prevents publication of every event and the view change. Use `commands.settle_operation` to publish progress or completion and [local storage](../local) for transactions.

The stored [command comparisons](src/commands_oracle_tests.blood), [write tests](src/commands_tests.blood) and [read tests](src/commands_read_tests.blood) exercise grants, stale revisions, lost responses, paging, cursor expiry and retries.
