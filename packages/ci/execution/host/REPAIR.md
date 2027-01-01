# Durable incident repair

The `ci.execution.repair` interpreter follows `execution/RepairFlow.ts` at
`ab9230be5db1`. It borrows an initialized private SQLite journal. The host
selects the trusted line and issuer. The flow tag is `ci/l1/repair`, the
action tag is `ci/l1/RepairStep`, and model invocation is disabled.

```blood
let options = ci.execution.repair.RepairOptions { issuer: "host", max_steps: 64 }
let result = ci.execution.repair.repair(db, directory, init, options)?
```

`repair` first settles pending quarantine work. It then answers the oldest
probe, acquire, replace or release request until the queue empties, a provider
refuses, or the step budget runs out. The held queue has a separate budget
of the same size. The default is 256 for each. A zero budget still checks
the quarantine barrier. `Repaired` contains the step count, ordered facts,
whether an incident remains open, and ordered `{oid, tag}` dispositions.
An open incident can require manual intervention even with an empty outbox.

Call `repair_step(db, directory, lineage, options)?` to answer at most one
request. It requires acknowledged quarantine and returns `.None` for an
empty repair queue. A successful probe can return `.Some([])`. Both entry
points propagate `ci.execution.line.LineError`.

## Supplied capabilities

* `Runner.probe(key, demand)` must measure the exact private checkout and
  ordered counterfactual edits. Return a trusted answer for the requested
  key and bracket. Probes run before acquisition.
* `ManagedRefs` owns the fenced authority. Validate the expected tip, fence,
  generation, incident and epoch on acquisition. Replace atomically, pin
  recovery, and replay the same durable receipt for the same intent after
  interruption. Release must be idempotent. Sync drops every captured commit
  above its anchor. Queue withdrawals and blamed commits use their own
  explicit drop sets.
* The full driver also requires `ci.execution.cache.Quarantine` and
  `ci.execution.derive.Observation`. Held commits are observed only after
  the lease and incident have cleared.

The package supplies no live ref implementation. All authority calls in
the native tests are synthetic.

## Restart behavior

No database transaction spans a provider call. The interpreter reconstructs
each operation before dispatch and again against the latest state on return.
This preserves arrivals held during the call. A successful answer and its
outbox acknowledgement commit together. A refused authority operation
records a fact and stays pending. A lost lease before replacement advances the fence on retry.
A textual conflict blocks the original tip as a whole and requests release.
Invalid evidence or a mismatched operation fails without acknowledging it.

Replayed survivors precede older arrivals built on the replaced tip.
An accepted derivation removes its held entry in the accepting commit.
Refusal records a fact first. Disposal then checks the exact state digest
and the current queue head in a separate compare-and-set. On conflict,
retry from the journal. A changed queue, new incident or new lease cannot
be disposed by the old result.

A refusal from the ref authority must name the acquisition or replacement
intent, or the lock ID for release. A mismatched refusal leaves the request
pending. A probe also stays pending if quarantine began during the run,
including when another worker finished the quarantine before its reply.

The tests compare 14 exact result bodies and 18 generated traces against
the pinned interpreter. The latter include the resulting state digest and
unacknowledged requests for every five-commit failure pattern with a red
tip, plus repeated infrastructure failure and flake clearance.

Run the guarded native suite from the repository root.

```sh
blood test --guard --engine native --all-reaching packages/ci/execution/host/src/repair*.blood
```
