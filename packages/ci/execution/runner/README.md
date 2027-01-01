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

This package ships no execution provider, bundle compiler, environment forwarding, repair scheduler or automatic build command. A matching digest alone cannot authenticate an engine.

## Recording and recovery

`LookupSink.record(batch)` is mandatory, even for red runs and empty lookup lists. It receives the request, full execution evidence, quarantine generation and ordered lookup records. The supplied journal sink opens another writer, checks the exact pending request and quarantine state, and writes the private batch to the journal's content-addressed blob store. It recomputes each record from the pending commit's obligations and the captured engine evidence. Substituting a different key, decision, obligation, signal, output digest or generation stops the batch before triage. It publishes the `measurement:<digest>` fact, cache records and resulting triage requests in one conditional journal step. A final barrier checks for intervening quarantines before the proof returns.

The verifier subsequently reloads the line and commits any promotion and acknowledgement. A rejected or interrupted sink cannot settle the answer. A failed write may leave an unreferenced blob. A crash after recording may leave the batch durable with the measurement still claimed. Reconcile the original engine result and all lookup records by key before resuming an unknown claim. Never resubmit a build solely because its response was lost.

Run `blood test --guard --engine native packages/ci/execution/runner/src/*tests.blood` from the workspace root. The tests use temporary Git repositories and SQLite journals, a read-only fixture bundle and synthetic evidence. They cover promotion, an anchored failure, graph changes during a request, cold re-verification, checkout substitution, rejected discovery, missing sink confirmation, projection rollback and evidence recovery after reopening. They never evaluate repository commands.
