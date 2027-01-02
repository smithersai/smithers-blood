# Private managed refs

The optional `ci.execution.refs` package implements `ci.execution.repair.ManagedRefs` over a private Git object store and SQLite. The host supplies an isolated `ci.adapters.git.Repository`, the same private journal directory and lineage used by repair, a stable exclusive owner ID and accepted commit orders indexed by source OID. The directory and mirror must survive restarts. Use a dedicated authority per line. All writers of that line must share the store and follow the companion-generation protocol.

```blood
let a = ci.execution.refs.Authority {
    repo: repo.clone(), directory: directory.clone(), lineage: lineage.clone(),
    owner: owner.clone(), orders: orders.clone(),
}
let recovered = ci.execution.refs.recover(a)?
provide { ci.execution.refs.Private(a.clone()) } {
    ci.execution.repair.repair_step(db, directory, lineage, options)?
}
```

The caller also provides the repair probe service, filesystem, process, wall clock, SQLite, unsafe and arena capabilities. No worker starts on import. Before accepting repair requests, use `advance(a, .None, tip)?` to provision an absent managed ref or `advance(a, .Some(old), next)?` for a fast-forward. Supply full commit IDs. The line name is a single ASCII alphanumeric, underscore or hyphen segment up to 128 bytes. The reducer's lineage digest fits this format.

## Ownership and publication

* Acquisition checks the expected Git tip, next fence and monotone logical generation. A live grant retried with the same owner and complete intent returns the original token. A changed tuple cannot refresh it or recapture a moved generation. The lease lasts 30 seconds. A host doing long work calls `renew(a, lock)?` every 10 seconds on a separate connection. Expired leases cannot renew or publish. Another acquisition needs the next fence.
* The adapter replays first-parent survivors on a newly materialized detached worktree beside the private mirror. Merge commits use mainline 1. Empty survivors still carry their source, new OID and accepted order. Replay uses `--keep-redundant-commits` with `--allow-empty` so both originally empty commits and commits made redundant by a drop survive on Git 2.39 and newer. Missing orders, a dropped root, duplicate or unknown removals, or a conflicting pick stop publication. The history window is bounded to 100,000 first-parent commits.
* [Replay](src/replay.blood) checks each survivor against its new parent and validates the changed paths. A non-UTF-8 patch uses the [raw replay digest](../../adapters/README.md#patch-bytes-and-identity). The [Latin-1 regression](src/raw_patch_tests.blood) checks the stored digest and an identical receipt after retry.
* Every advance and replacement compares the exact old OID of the generation ref, including absence. A matching managed tip cannot override a changed generation. One `git update-ref --no-deref --stdin` transaction pins the old tip and updates the managed, intent and generation refs. The only published names are under `refs/smithers/{managed,intent,gen,recovery}/`. Git runs with fixed arguments and a restricted environment, with hooks, repository executables and remote protocols disabled. The host owns the private mirror and its scratch parent.
* The recovery pin is `refs/smithers/recovery/<lineage>/<fence>`. Publishing a replacement creates this pin at the old tip. If that name already exists, Git rejects the entire transaction and leaves every ref unchanged. A pin retains the old history indefinitely. This version performs no automatic pruning. Preserve pins for at least 30 days and while recovery is unresolved. Retention increases local storage use.

## Recovery and retries

If replay stops before recording an intent, a retry under the same live grant looks for a fresh sibling directory. It skips occupied checkout names and corresponding Git registrations, including dangling links. It checks at most 32 names per lease and returns `Unavailable` on exhaustion. Only the checkout created by that invocation is eligible for cleanup. Inspect interrupted worktrees and their registrations separately before removing them. A lease name alone does not establish ownership.

`advance` is a strict compare-and-swap operation. A lost reply can leave the managed ref at `next`, but a replay with the old `expected` value still returns `ExpectedMismatch`. A matching destination cannot establish which caller published it. Re-read the managed ref and reconcile the current line before deciding whether another advance is needed. Only a replacement has a durable intent and a replayable receipt.

The authority uses the three original `l1_ref_*` tables plus `l1_ref_grant`, which binds the lease, captured companion and full replacement response to a fence. Initialization adds the generation column on earlier databases. Older grants with no binding cannot authorize a write or provide a safe receipt replay. Reconcile such leases separately before resuming with a new fence.

The intent is first committed as `written`. A second immediate transaction checks the active lease again and serializes the Git update with settlement. Git and SQLite have separate durability boundaries. After interruption, `recover(a)?` returns intents newly confirmed as applied. A matching companion, generation, recovery pin, tip and stored grant establish publication. An unlanded intent is marked aborted. Inconsistent evidence remains unresolved and fails closed. Preserve the database and all private refs for inspection. Repeating a recorded replacement returns the original receipt only for the bound lock and exact dropped list. A duplicate release has no effect on any subsequent lease.

Run `blood test --guard --engine native packages/ci/execution/refs/src/*tests.blood` from the workspace root. The tests use new temporary bare repositories and SQLite files, including injected failure just after Git commits, generation movement under an unchanged tip and lost journal dispositions for all three repair operations. They never move a user's branch or contact a remote.
