# Verify a committed line

The optional `ci.execution.host` package implements the Layer 1 verifier over the [SQLite journal](../journal/README.md). The derive-only package keeps its existing dependencies. Loading the host package starts no worker and grants no runner. The caller opens and initializes a private journal and supplies the normal journal capabilities and a trusted `ci.execution.verify.Runner` layer.

Inside those providers, choose one entry point.

```blood
let result = ci.execution.verify.verify_once(db, directory, lineage)?
let results = ci.execution.verify.leapfrog(db, directory, lineage, 64)?
let recorded = ci.execution.verify.verify_round(db, directory, lineage, run)?
```

* `verify_once` handles the outstanding measurement or schedules the latest eligible unsafe tip. It returns `{outcome, oid, complete, facts}`. Idle has a null OID. Only a complete promoted proof reports `verified`. An attributable red proof can open a reconciliation incident and report `diverged`. The remaining outcomes are `denied` and `stale`.
* `leapfrog` omits idle results and stops at the first outcome other than verified or at the bound. Commits arriving during a measurement replace the pending tip. Intermediate revisions receive no proof or training label.
* `verify_round` records up to 64 results under the digest of `["ci/l1/verify", lineage, run]`. Supply a nonnegative safe integer for each logical round. Replaying a settled round returns its original results even after the line moves. The host can register this operation as its durable action. There is no implicit workflow registration.
* For process-local coordination, share one `let owner = ci.execution.verify.make_verifier()` and `defer ci.execution.verify.close(move owner)`. `owner.kick(db, directory, lineage)?` coalesces concurrent kicks for that line and the current owner takes another turn. `owner.active(lineage)` reports local ownership. Keep SQLite connections separate across concurrent workers.

## Runner contract

`Runner.measure(state, request)` returns `ci.chain.core.Answer` or fails with `ci.execution.line.LineError`. The host authenticates the engine, issuer and evidence, checks the executed checkout and platform against the frozen plan, honors cold mode and retains an independently recoverable result under the exact request key. The journal and verifier cannot attest that a host actually ran a build.

The verifier reconstructs the request from the accepted spine and compares it to a strictly decoded outbox row before dispatch and again before publication. A missing demand never defaults to warm. Cold repair requires the incident's recorded successful cold probe, captured OID, fresh mode and incident ID as the attempt. A held head lock, altered subject, key, mode or unit order, outstanding cache quarantine or malformed pending row blocks execution or publication. Only a trusted quarantine consumer can close that barrier after performing its work.

No database transaction spans the runner call. The verifier reloads current authority, checks the join and proof, then applies the reducer's observation and any attributable labels in one journal step with the acknowledgement. This is stricter than independently committing observation, acknowledgement and learning. Mismatched, unauthorized or malformed evidence cannot teach the classifier. A decoded proof of a different revision consumes the answered request as a denial. A stale envelope or undecodable body leaves the request unresolved.

## Restart and retry

1. A settled measurement can be folded after a restart by calling `verify_once` again. Projection failure rolls back the step and acknowledgement together. No second measurement is issued.
2. `runner:unknown` means a claim was recorded but no usable answer was settled. Reconcile with the runner by key. Only after independently authenticating the original answer, call `ci.execution.line.settle(db, lineage, key, std.json.encode(answer))?` and resume. The first settlement wins. Leave the claim blocked if its outcome cannot be established.
3. `journal:reload_or_new_measurement` means the line changed or the requested measurement key cannot be enqueued. Reload the line and resume a matching pending request. If that key was already consumed, another kick or round ID cannot authorize the same measurement. Accept a newer commit through the reducer, or follow an authorized incident through its cold probe to obtain a distinct fresh request for the same revision. Never reset an acknowledgement or manufacture a new attempt.
4. `verifier:unknown_round` requires host reconciliation of the interrupted round. An unfinished round is distinct from an individual measurement. Its historical results cannot be reconstructed solely by rerunning the latest tip. Resolve outstanding measurement claims before requesting any new round.

Run `blood test --guard --engine native packages/ci/execution/host/src/verify*tests.blood packages/ci/journal/src/outbox_tests.blood` from the workspace. The tests use real SQLite files, a second connection, injected transaction failures and synthetic answers. They exercise proof admission and replay without contacting a provider or claiming a live build.
