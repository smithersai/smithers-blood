# CI adapters

## Read a local checkout

[Git](src/git.blood) needs filesystem and process capabilities. Supply an absolute, canonical checkout and a fresh directory name under an existing private parent outside that checkout. Use `git.isolate(path, checkout, "local")` to capture the committed HEAD. Call `git.cleanup(snapshot.repo)` on exit, including on failure.

Isolation uses a full local bare clone without hardlinks, alternates, remote access or inherited credentials. It needs disk space for a second copy of the local object database. A partial clone must already have the objects needed for analysis. Uncommitted edits and untracked files stay out of the snapshot. Each subsequent sync gets a new snapshot.

* [first_parents](src/git_objects.blood) takes the newest requested suffix and returns it oldest first. Ask for one extra commit to identify the boundary. The maximum is 100,000. Merge patches compare with the first parent explicitly.
* [list_tree](src/git_objects.blood) preserves tabs and newlines in paths. [read_blobs](src/git_blobs.blood) reads a bounded batch with strict UTF-8, 256 KiB per object and 64 MiB total by default. Use `read_blob_bytes` for binary data.
* [materialize](src/git_isolate.blood) creates a separate detached worktree. The caller owns that directory. A tracked symlink becomes an ordinary file. Materialization grants no permission to execute repository code.

Run `blood test --guard --engine native --all-reaching packages/ci/adapters/src/` with Git at `/usr/bin/git`. The [Git tests](src/git_tests.blood) create temporary repositories, including a merge and a detached linked worktree. They exercise missing objects, early subprocess exits, checkout preservation, path ownership and cleanup.

## Inspect a tree without running its commands

Use [read_tree](src/observation.blood) with the tree ID returned by `commit_info`. It reads selected manifests and workflows up to 256 KiB. Other paths retain Git object identities, and symlinks and submodules are excluded. The [registry](src/languages_inventory.blood) and [planner](src/languages.blood) compute build units, inputs and outputs.

[checks_of](src/observation_checks.blood) inventories workflows and package test scripts in deterministic order. Each workflow check carries the trigger, job, step, runner and digest of the typed matrix cell. Literal matrices expand up to 64 cells per job. A dynamic, irregular or larger matrix produces one blocked job. Reusable workflows, unsupported actions and jobs with only setup steps stay visible.

A local run stands for branch pushes and pull requests. A workflow limited to other triggers gets an exclusion witness per job. A false guard gets a witness only if every applicable event agrees. Unknown conditions still require evidence. For example, a valid negative exponent in `-1.5e-2 < 0` can be evaluated. A second sign in `--1 != 1` leaves the check required and produces no exclusion witness. The [bounded expression reader](src/observation_expression.blood) handles literal values, matrix fields, event names, comparisons, boolean operators, status functions and string predicates. A guard that needs runner state or an unsupported expression stays unknown. An unresolved command, working directory or runner expression blocks that check. The reader never obtains secret values.

Use [inspection_of](src/observation_inspection.blood) for a permissive reference preview and `strict_inspection_of` for a local decision. Both preserve malformed files as blockers. Strict inspection also records malformed steps and invalid package test fields alongside valid checks, and refuses checkout escapes, ambiguous origins and colliding build labels. Only platform-compatible, unblocked checks contribute commands. [Setup actions](src/observation_setup.blood) record requested toolchains. A pinned runtime or unsupported checkout blocks the job. Missing, cyclic and unavailable [prerequisites](src/observation_needs.blood) block dependents. Direct reverse dependencies contribute to the obligation identity. An emitted build unit always has a declaration. Dependencies through omitted roots are preserved.

See [setup and dependency cases](src/observation_setup_tests.blood), [workflow applicability](src/observation_workflow_tests.blood), [inspection](src/observation_tests.blood), [tree](src/observation_git_tests.blood) and [language](src/languages_tests.blood) tests. A check declaration is data. No repository script runs during inspection.

## Convert authenticated measurement evidence

The [build adapter](src/build.blood) accepts a private synthesized workspace only when the engine explicitly confirms isolated discovery and returns no repository package files. Validate the engine's evidence with [decode_evidence](src/build_evidence.blood). Keep the private checkout under the host's control through dispatch.

1. Use the current pending request from `ci.chain.heads.schedule` or a fresh repair verification. Materialize its commit in a new private worktree. Call [`observe_checkout_on(repo, directory, oid, platform)`](src/build_checkout.blood) with the full commit ID and the same trusted engine platform used during derivation, such as `linux-x64` or `darwin-arm64`. The adapter verifies the detached checkout and reads its own tree. Keep the worktree private for the entire attempt.
2. Before dispatch, call `checkout_graph(state, key, demand, observation)`. It checks the active verifier, current epoch and tip, reconstructs the requested graph from the checkout and frozen obligations, and checks the platform and environment separately. Two architectures can produce the same graph. Use the returned graph even when a newer commit has arrived. An absent unit, a blocked workflow or a stale subject stops dispatch.
3. Supply the exact ordered `//:<unit>` patterns to the authenticated engine. A fresh request requires a cold run. Call `measure_checkout(state, key, demand, issuer, evidence, observation)` with the latest state. It repeats the binding checks and requires the local target labels, so a matching suffix from another package cannot stand in for the requested work. Persist the lookup records before delivering the answer to the chain reducer.
4. The independent chain checker decides promotion. A reused row needs an unrevoked producer in the same trust scope for the exact unit, observed input digest, action key and output digest. A failed run and a reconciliation probe identify the same sorted set of failing units.

The three-argument `observe_checkout` is for plans explicitly inspected as `local`. It refuses required OS-specific runners so a missing platform cannot silently drop their units. The host owns physical platform selection, engine authentication, execution isolation and the association between the response and this checkout. A platform string or graph digest alone proves none of these.

[Lower-level projections](src/build_replies.blood) accept a trusted input map via `measure_observed`. The diagnostic `measurement` path can retain disagreeing engine inputs for the checker. If an engine input coincides with a planned value without an independent observation, issuing a measurement fails with `Error.Lost`. Direct callers of `proof_of` also get an encoding refusal for an ambiguous match or a foreign label aliasing a planned unit. These helpers do not verify a checkout. Missing outputs and missing witnesses have distinct constant digests.

[The optional checkout runner](../execution/runner/README.md) connects these helpers to the durable verifier. Pass the observed generation to `measure_checkout` when present. Use `pending_records` only after joining the request to the current verifier and checking its outbox entry.

### Cache evidence

`decode_evidence` accepts the engine's optional integer `cacheReads`. A cold run must have zero reads when counted. A warm run cannot claim a cold bypass. A stored publication requires an actual output. Both a fenced publication and a refusal to store require a reason and its fingerprint. The lookup outcome describes the read, independently of whether publication was fenced.

Use `lookup_records(evidence, context, obligation_of)?` with the generation observed when the host started the run. The call is fallible and requires internally consistent evidence. Bind each output by the exact target label. An expected reuse with cause `not_reused` supplies a non-catastrophic unexpected-miss signal. A deliberate bypass, a first run or changed inputs supply none. The [reference vectors](src/build_tests.blood) exercise 32 combinations from [Build.ts at ab9230be](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/adapters/Build.ts).

The [recorder](src/recorder.blood) interprets a transcript from a trusted sensor. Supply a real VM guard result separately. Relative trace paths require an absolute POSIX working directory. Unknown, incomplete and out-of-scope observations cannot establish confinement.

The host must authenticate the evidence and supply the authoritative line state. The adapters do not launch a sensor or turn on CLI promotion. [Proof migration](../journal/README.md) explains how to handle older stored proofs.

See [measurement through the verifier](src/build_checkout_tests.blood), [private checkouts](src/git_checkout_tests.blood), [reuse and input provenance](src/build_provenance_tests.blood), [proof and lookup tests](src/build_tests.blood), [evidence validation](src/build_validation_tests.blood) and [recorder fixtures](src/recorder_tests.blood). The tests cover both complete and mixed evidence, invalid cache receipts and unobserved reads.

## Probe a failure in isolation

Provide a trusted [ProbeEngine](src/build_probe.blood) layer. Call `run_probe_on(state, request, issuer, repo, directory, platform)` with the accepted state, the exact outstanding request from the journal, an authorized issuer, the private mirror, a fresh sibling directory and the trusted engine platform. The earlier `run_probe` form selects only `local`. It reconstructs the pending key, predicate, commit and ordered tree edits before materialization. It also checks the current graph against the accepted tip.

A normal probe rebuilds the historically frozen graph from a clean detached checkout. A [counterfactual](src/git_probe.blood) starts at the named base, applies each requested change, then reverts each requested change. A merge uses its first parent as the mainline. The adapter replans from the resulting staged tree under the line’s obligations. The engine receives the tree ID, directory, platform, graph and every target. It must use the trusted synthesized workspace, run cold, authenticate the response and return `.None` if any of these guarantees is unavailable.

An unplannable or blocked graph, conflicting tree, missing engine result, warm hit, skipped or missing target, or contradictory verdict yields `infra`. It assigns no blame. Dispose of the private directory after each call, including failures. These adapters never edit the original checkout or publish refs.

[Git regressions](src/git_probe_tests.blood) compare resulting trees to real commit trees. [Probe regressions](src/build_probe_tests.blood) exercise the entire request, private checkout, test interpreter and incident reducer. The interpreter inspects fixture files and never evaluates repository code.

## GitHub branch settlement

The optional [GitHub adapter](github/GITHUB.md) separates REST request construction, read-after-write reconciliation and proof authorization. The host must inject the transport and authority. Local inspection installs neither.
