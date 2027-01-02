# Trusted checkout runner

`ci.execution.runner` connects the [durable verifier](../VERIFY.md) to the [Git and build adapters](../../adapters/README.md). This optional package supplies the checkout, admission checks and lookup recorder. The host selects an authenticated engine. Nothing runs when the package is imported.

## Wiring

Open the line's journal in a private directory, initialize it, and isolate the repository in a separate private scratch directory. Supply the usual journal capabilities, filesystem and process services and an implementation of `ci.execution.runner.Engine`. Within those providers, the host can install the two layers for one verification call.

```blood
let options = ci.execution.runner.Options { issuer: issuer.clone(), platform: platform.clone() }
provide {
    ci.execution.runner.LookupSink.Journal(directory.clone()),
    ci.execution.runner.BuildRunner(repo.clone(), move options),
} {
    ci.execution.verify.verify_once(db, directory, lineage)?
}
```

The issuer must have both measurement and proof authority on the line. Supply the same explicit platform used to derive the subject. The verifier claims the request before dispatch. The runner creates a new detached worktree beside its private mirror and removes it on return only if its file identity is unchanged. A pre-existing path is refused. The host retires the private mirror, including its Git worktree metadata, and owns cleanup after interruption. `measure_at` accepts an already leased worktree for hosts managing their own lifetime. Keep it private throughout the call and use the verifier for durable scheduling.

The runner reconstructs the requested revision's graph from its own tree, frozen obligations and rules. It checks the current tip separately. A newer tip cannot supply the graph or observed inputs of an older request. The engine receives the exact local target labels in request order.

## Engine responsibilities

* `discover(job)` lowers only the supplied graph into an immutable private bundle outside repository checkouts. Return the graph digest and the absolute workspace file. Discovery must ignore repository declarations and report no package files. The runner checks the digest, file type, read-only permissions and discovery flags, then checks the checkout again.
* `run_with_evidence(job, request)` executes the synthesized request in the host's isolated environment and returns an authenticated `Run` bound to the request key and graph digest. The host verifies the bundle bytes and owns engine identity, confinement, environment, cache fences and recovery by request key. Use the job's trust partition for reads and publication and return the generation used, or null when no quarantine backend is configured. Cold runs disable cache reuse. The runner checks evidence consistency before accepting it.
* `ColdEngine(partition)` supplies `ci.adapters.build.ProbeEngine` for `run_probe_on`. The probe adapter owns the private index and ordered counterfactual plan. A missing or invalid cold result produces an infrastructure outcome. The caller owns probe worktree cleanup.

The [optional comparison engine](../explicit/README.md) runs one approved native file comparison on a trusted host. Other engines must provide their own bundle compiler, execution policy and isolation. A matching digest alone cannot authenticate an engine.

## Cold execution

Discovery runs before a lease is created. For each cache-disabled request the [runner](src/cold.blood) exclusively creates a mode-0700 sibling of the private checkout under its host-controlled, non-writable-by-others parent. Use `engine_environment(job, pinned_environment)?` in the installed engine and pass the returned list as the complete subprocess environment. Warm calls preserve the supplied list. Cold calls replace the Go build and module caches, Cargo target directory, uv, pip, Bun and npm cache paths with per-tool paths under the lease. The runner reads no ambient variables.

A pre-existing directory blocks dispatch. Cache state from a failed or interrupted attempt cannot be adopted. On normal return or an engine error the runner checks directory identity, permissions and canonical path before removing that tree. Loss of ownership or failed cleanup prevents delivery. A hard process termination can leave a directory behind. Inspect it through the host's recovery policy before authorizing another attempt.

Use `run_synthesized(job)?` for standalone trusted engine dispatch. It provides the same discovery, cache isolation and evidence checks without issuing proofs or committing a journal step. The host must enforce confinement and ensure every tool honors the scoped environment. The read count covers the engine result store. It cannot prove an arbitrary child process made no external reads. A cold result must explicitly report zero reads and contain neither reused targets nor hit or miss rows.

## Recording and recovery

`LookupSink.record(batch)` is mandatory, even for red runs and empty lookup lists. It receives the request, full execution evidence, quarantine generation and ordered lookup records. The supplied journal sink opens another writer, checks the exact pending request and quarantine state, and writes the private batch to the journal's content-addressed blob store. It recomputes each record from the pending commit's obligations and the captured engine evidence. Substituting a different key, decision, obligation, signal, output digest or generation stops the batch before triage. It publishes the `measurement:<digest>` fact, cache records and resulting triage requests in one conditional journal step. A final barrier checks for intervening quarantines before the proof returns.

The verifier subsequently reloads the line and commits any promotion and acknowledgement. A rejected or interrupted sink cannot settle the answer. A failed write may leave an unreferenced blob. A crash after recording may leave the batch durable with the measurement still claimed. Reconcile the original engine result and all lookup records by key before resuming an unknown claim. Never resubmit a build solely because its response was lost.

Run `blood test --guard --engine native packages/ci/execution/runner/src/*tests.blood` from the workspace root. The tests use temporary Git repositories and SQLite journals, a read-only fixture bundle and synthetic evidence. They cover promotion, an anchored failure, graph changes during a request, cold re-verification, checkout substitution, rejected discovery, missing sink confirmation, projection rollback and evidence recovery after reopening. They never evaluate repository commands.

## Audit one revision

Use `audit` for a speculative check. The host provides the same trusted `Engine` as the verifier and passes the stored run number for the logical operation. The audit installs its own journal sink.

```blood
let call = ci.execution.runner.Audit {
    lineage: lineage.clone(), oid: oid.clone(), cold: true, run: 7,
}
let request = ci.execution.runner.audit_request(state, call)?
let result = ci.execution.runner.audit(db, directory, repo, options, call)?
```

The preview returns the key and exact ordered units for an engine permit. The worker loads the authoritative line again. A missing revision, an active verifier, a lock, an incident, a blocked requirement or an empty plan stops dispatch. The runner reconstructs historical graphs at the named revision. The key matches Smithers `api/LocalRuntime.audit` at `ab9230be` and includes the lineage, revision, cold flag, run and line sequence.

If all checks are blocked, the plan can contain zero runnable units. The audit reports `blocked_check` for the first required blocker, including a false condition without a supporting witness. It returns `no_checks` only when the plan is empty and no required blocker remains. The [audit tests](src/audit_tests.blood) exercise both outcomes.

The temporary checkout binding never enters the line. The journal records the attempt and cache lookups. An audit cannot change either head, create a verified anchor, start a repair or teach the classifier. A complete result describes the requested check only. Inspect `result.denials` on failure. Even a failed test can have a valid measurement envelope.

Retry with the same operation identity after a lost response. A settled answer is checked against the current issuer, subject, platform, quarantine counter and proof authority before use. A revoked proof can no longer pass. A claimed key with no durable answer returns `runner:unknown` and requires reconciliation. Never allocate a new run number just to retry. The host must serialize line updates for a logical request because a later sequence has a new key.

The [audit tests](src/audit_tests.blood) use isolated Git histories, native SQLite and a synthetic engine. They include a newer graph on the branch, both check outcomes, cold execution, restart, invalidation and refusal before execution.
