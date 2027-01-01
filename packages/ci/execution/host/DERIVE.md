# Derive one commit against a durable line

Use `ci.execution.derive.derive_commit(db, directory, init, commit)?` with a private [initialized journal](../../journal/README.md) and an `Observation` provider. The [local Git helper](../README.md) handles the standalone case where the caller owns the commit transaction.

The host reads the authenticated state once. Only an absent line uses the caller’s initial trust, issuers, rules and toolset. A provider answers `inspect(key, demand)` for the frozen tree, then `analyze(key, demand, commit)` for the derived graph. These read-only calls take place outside a database transaction. The reducer checks both inputs against the same original state.

* An accepted result stores the verdict, optional decision and `accepted:<oid>` together. A blocked arrival can be accepted into a held queue without a decision. Acceptance alone never verifies a build.
* A refusal records `refused:<reason>` beside the unchanged state. A duplicate is a refusal even when an earlier caller accepted that commit.
* An observation error fails without a step. On a write conflict, reload the journal and reconsider the pending work. A storage failure can leave an unreferenced immutable blob.
* To resume a held arrival, obtain the first available item with `ci.chain.reconcile.next_held(state)`. Call `derive_held(db, directory, init, commit, ci.chain.core.state_digest(state)?)`. A changed state, a lock, an incident or a different first payload stops the worker before observation. An accepted derivation removes the item atomically. The repair worker must record disposal of a refused item using the original checkpoint.

The exported tag and action name correspond to `ci/l1/derive` and `ci/l1/DeriveStep`. There is no automatic background worker or RPC registration.

## Reproduce the comparison

The test reopens SQLite for each of five commits. It compares 35 responses and cumulative journal data to [DeriveFlow at ab9230be](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/execution/DeriveFlow.ts). It also checks rollback on an injected SQLite failure, read outages, frozen authority and queue ordering.

```sh
blood test --guard --engine native packages/ci/execution/host/src/derive_tests.blood
```

To check the test vectors against a Smithers checkout with its dependencies installed, run this optional development command from the Blood workspace.

```sh
bun packages/ci/execution/host/test/compare.ts /path/to/smithers/packages/ci
```
