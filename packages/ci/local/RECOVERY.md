# Recovering a verification

A trusted host opts in by supplying `Call.origin` and `Call.target` when submitting `verify` through `ci.local.answer`. The origin identifies the checkout. The target pins the checkout's commit at acceptance. Both come from the host. The verified object is `input.oid`, which can be an older managed revision.

An unconfigured host omits the target for verification. That path can settle `blocked` with `build_unavailable` and takes no persistent verification checkpoint. Existing attach and sync checkpoints have no `verification` field and remain readable.

## Identity and retries

The operation ID links `Facts.pending` to the request row containing the principal, idempotency key, canonical body digest and original operation. `Pending.verification` retains the requested OID and the cold and speculative flags. A retry rechecks the grant and request body. A different checkout, caller, method or revision cannot claim the work.

For an automatic retry, use `pending_key` with the original origin, principal and method **verify**. If the revision was implicit, call `request_rev` with the supplied or recovered key. For checkout HEAD pass `true` as the fourth argument to `factory_context`. A different resolved object under the same key is a conflict. To retrieve the original result after HEAD moves, look up the operation or resubmit the original OID and body. Request keys have the existing 30-day retention window.

| State at restart | Response to an authenticated retry | Host action |
| --- | --- | --- |
| Accepted | Original operation and checkpoint. A trusted worker may receive the dispatch again. | Win the single transition to `running` before starting work. Another claimant gets a conflict. |
| Running | Same operation with `running = true` and the frozen checkpoint, without another dispatch. | Under the exclusive worker lock, reconcile an interrupted attempt from authenticated evidence or settle `unknown` with an interruption issue. |
| Done, failed, blocked or unknown | Saved operation, no dispatch or additional event. | Return the saved state. Use a new key for a new attempt. |

A status read never schedules work. A running checkpoint does not establish whether a runner finished. The adapter owns the worker lock and the decision to record an interruption. Restart alone cannot authorize repeating an external action.

## Settlement

1. Commit the `running` transition before calling the trusted runner. It captures the epoch, time and most recent proof ID for the requested object. Only one worker can claim the transition.
2. For a history fold, use the same operation's expected steps and decision checkpoints as sync. Fold through the original checkout target. An already managed line at that target needs no extra sync. The requested verification OID stays fixed throughout.
3. Authenticate the measurement against the current plan, verifier and revision. Use `ci.local.settle_measured` to save the result and settle the operation in one transaction. For success supply the complete wire proof in `patch.proof` and the requested OID in `patch.oid`. For failure provide the requested OID and omit the public proof. The row used for settlement must include the observation. If combining the writes in one transaction, read the row after inserting the observation.
4. A successful settlement checks the active spine and epoch, decision, revocations, latest observation, full proof equality and cold requirement. The prior proof ID cannot satisfy the attempt even at the same millisecond. A later incomplete observation blocks a previous success. A speculative check cannot publish a safe-head event or open a repair. Failed, blocked and unknown outcomes require no positive receipt.

The local store assumes an authorized measurement writer. It checks the durable observation against the requested operation. It cannot establish the runner's identity from a projection or infer that a matching command succeeded from its exit code.

## Publish one result

```blood
let observed = ci.local.view.Observation { complete: result.complete, at: now, cold: result.cold }
let item = ci.local.view.measurement_of(result.proof, observed)?
ci.local.settle_measured(db, layer, progress, item, now)?
```

Pass the journal snapshot after verification, with no injected measurement history. This method inserts one new proof identity. It reads back the stored summary and attempts, checks the frozen request and publishes the operation, events and facts before committing. If any write or check fails, the whole transaction rolls back. [Fault-injection tests](src/settlement_tests.blood) abort the final facts write and reopen the database after a successful retry. An independent observation can still be retained with `measured`. Always use the operation key to recover a lost settlement reply.

## Verification

```sh
blood test --guard --engine native packages/ci/local/src
blood test --asan --engine native packages/ci/local/src
```

[The recovery tests](src/verify_recovery_tests.blood) reopen SQLite after acceptance, after the running transition and after terminal settlement. They also cover changed inputs, denied retries, missing or stale proof, equal timestamps, an interrupted worker, and verification of an older revision during a fold. The fixtures never execute checkout commands.
