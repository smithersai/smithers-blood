# CI adapters

## Read a local checkout

[Git](src/git.blood) needs filesystem and process capabilities. Supply an absolute, canonical checkout and a fresh directory name under an existing private parent outside that checkout. Use `git.isolate(path, checkout, "local")` to capture the committed HEAD. Call `git.cleanup(snapshot.repo)` on exit, including on failure.

Isolation uses a full local bare clone without hardlinks, alternates, remote access or inherited credentials. It needs disk space for a second copy of the local object database. A partial clone must already have the objects needed for analysis. Uncommitted edits and untracked files stay out of the snapshot. Each subsequent sync gets a new snapshot.

A [shallow source](src/git_shallow_tests.blood) stays shallow. The isolated copy preserves the boundary commit and tree IDs, even when its original parent object is unavailable. Traversal sees the boundary as the oldest visible commit. On a cut, `commit_info` reports the physical parent IDs from the commit header even when Git traversal hides them. `changes_of` returns that metadata with no delta. `changed_files`, `patch_of`, cherry-pick and revert refuse to treat the cut as an addition of the whole tree. A true root retains the initial delta even if listed in shallow metadata. A missing link to an existing line cannot be used to advance it. Deepen the source until the recorded tip becomes reachable and sync again.

* [first_parents](src/git_objects.blood) takes the newest requested suffix and returns it oldest first. Ask for one extra commit to identify the boundary. The maximum is 100,000. Merge patches compare with the first parent explicitly.
* [changes_of](src/git_objects.blood) returns `(CommitInfo, Option<Change>)`. An empty change on complete history has a present delta with no paths and an empty text patch. Resolving hidden ancestry caps the commit object at 16 MiB and parent headers at 128 KiB. Invalid or oversized input fails closed.
* [list_tree](src/git_objects.blood) preserves tabs and newlines in paths. [read_blobs](src/git_blobs.blood) reads a bounded batch with strict UTF-8, 256 KiB per object and 64 MiB total by default. Use `read_blob_bytes` for binary data.
* [materialize](src/git_isolate.blood) creates a separate detached worktree. The caller owns that directory. A tracked symlink becomes an ordinary file. Materialization grants no permission to execute repository code.

### Patch bytes and identity

`Change.patch` now holds a [typed patch](src/git_patch.blood). Match `.Text { value }` for a trimmed UTF-8 patch or `.Raw { bytes }` for the complete output of `git diff-tree -p` when UTF-8 decoding fails. This distinction matters for files such as Latin-1 text without NUL bytes. The existing `patch_of` text helper still rejects invalid UTF-8. Changed names are read separately with NUL delimiters. Invalid UTF-8 in a path, manifest or workflow remains an error wherever strict decoding is required.

Call `patch_digest(move change.patch, .Derive)` when attaching. Use `.Replay` for a replayed survivor. Each cell gives the input to `ci.chain.canonical_digest`. Here `h` is the lowercase hexadecimal SHA-256 of the exact raw patch, including any final newline.

| Git output | Derivation | Replay |
| --- | --- | --- |
| UTF-8 | `["patch", value]` | `value` |
| Invalid UTF-8 | `["patch-bytes-v1", h]` | `["replay-patch-bytes-v1", h]` |

Valid text keeps the existing encodings. The pinned [TypeScript decoder](https://github.com/smithersai/smithers/blob/4b2ef0181be25bc11a960d558491027a0a6ac9f0/packages/ci/src/adapters/ChildIO.ts#L33-L36) replaces malformed bytes with U+FFFD. Blood deliberately preserves the distinction between malformed sequences and a literal replacement character. [Byte vectors and Git fixtures](src/git_patch_tests.blood) exercise both cases and path refusal. The 32 MiB patch output bound and the canonical JSON limit for text remain in effect.

Run `blood test --guard --engine native --all-reaching packages/ci/adapters/src/` with Git at `/usr/bin/git`. The [Git tests](src/git_tests.blood) create temporary repositories, including a merge and a detached linked worktree. They exercise missing objects, early subprocess exits, checkout preservation, path ownership and cleanup.

## Inspect a tree without running its commands

Use [read_tree](src/observation.blood) with the tree ID returned by `commit_info`. It reads selected manifests and workflows up to 256 KiB. Other paths retain Git object identities, and symlinks and submodules are excluded. The [registry](src/languages_inventory.blood) and [planner](src/languages.blood) compute build units, inputs and outputs.

[checks_of](src/observation_checks.blood) inventories workflows and package test scripts in deterministic order. Each workflow check carries the trigger, job, step, runner and digest of the typed matrix cell. Reusable workflows, unsupported actions and jobs with only setup steps stay visible.

[Root manifests](src/observation_manifests.blood) imply `cargo test`, `zig build test`, or `go test ./...` for a root `Cargo.toml`, `build.zig`, or `go.mod`. A root `pyproject.toml` implies `pytest` only when it mentions the word `pytest` or a path starts with `tests/`. A root package check or any workflow that may run takes precedence, including a blocked check. A placeholder test script or a workflow with a proven exclusion leaves room for inferred checks.

The optional `host_tools` map on `checks_of` and the inspection helpers distinguishes an unknown host (`.None`, the default) from a known inventory. An inferred command missing from the supplied tool families stays required with a `missing_tool:<command>` blocker. For example, a missing `rust` entry blocks `cargo`. Discovery alone never runs those commands or issues evidence.

[Literal matrices](src/observation_matrix.blood) expand axes in ordinal name order and preserve the order of each axis’s values. An `exclude` entry removes every combination that matches all its keys, with exact types and case. For example, the string `"1"` does not match the number `1`. Each `include` entry extends every remaining combination that agrees on the original axes. A later entry may replace an added field. An entry that matches no combination creates a separate row. With no axes, every include entry becomes its own row.

The product may contain up to 4,096 combinations before exclusions. The final result must have 1 to 64 cells. An absent or empty matrix gives one empty cell. Computed values, malformed entries, an exclusion naming an unknown axis, or an out-of-bounds result produce a single blocked job with the `matrix` reason. The [matrix tests](src/observation_matrix_tests.blood) compare the ordered, typed cells and refusal cases with the Smithers reference.

A local run stands for branch pushes and pull requests. A workflow limited to other triggers gets an exclusion witness per job. A false guard gets a witness only if every applicable event agrees. Unknown conditions still require evidence. For example, a valid negative exponent in `-1.5e-2 < 0` can be evaluated. A second sign in `--1 != 1` leaves the check required and produces no exclusion witness. The [bounded expression reader](src/observation_expression.blood) handles literal values, matrix fields, event names, comparisons, boolean operators, status functions and string predicates. A guard that needs runner state or an unsupported expression stays unknown. An unresolved command, working directory or runner expression blocks that check. The reader never obtains secret values.

A step’s `shell` overrides job and workflow defaults. The [template reader](src/observation_shell.blood) recognizes bare `bash` and `sh` or a template ending in the exact word `{0}`. Supported options are `-e`, `-u`, `-x`, their combinations, and `-o pipefail`, including `-eo pipefail`. Bash also permits `--noprofile` and `--norc`. A path, a different program, or an unrecognized option keeps the check blocked. The upstream inventory preview preserves the raw script. Strict inspection binds the selected shell and its flags into both the command digest and the declaration. Explicit bare `bash` and `sh` use [GitHub's documented defaults](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstepsshell). A template supplies its own flags. In a strict declaration, `-c` takes the entire quoted script as one argument. This represents option and pipeline behavior without creating a runner script file. A real runner can give a script a different `$0` or `BASH_SOURCE` path.

When a workflow `run` step has no shell at any scope, the strict POSIX plan uses `bash -e -c` on the quoted script. An intermediate failing command stops the step. For a pipeline, the last command determines success unless the script enables `pipefail`. Explicit `shell: bash` enables `pipefail` and explicit `shell: sh` uses `sh -e`. A missing Bash fails the step. The private host never retries a script under another interpreter. Windows jobs that would default to PowerShell remain blocked. Package test scripts keep their own command semantics. [Native tests](src/observation_shell_tests.blood) exercise these distinctions with fixed scripts and an unavailable search path.

Inspection never invokes an interpreter. The explicit comparison runner rejects a shell wrapper that differs from the approved command.

The local comparison host uses a fixed environment. Strict inspection reports `workflow_env` when an otherwise eligible command declares a nonempty `env` at the workflow, job or step level. It omits the values from the graph. An empty mapping adds no requirement. A step proven inapplicable retains its exclusion witness.

Use [inspection_of](src/observation_inspection.blood) for a permissive reference preview and `strict_inspection_of` for a local decision. Both preserve malformed files as blockers. Strict inspection also records malformed steps and invalid package test fields alongside valid checks, and refuses checkout escapes, ambiguous origins and colliding build labels. Only platform-compatible, unblocked checks contribute commands. [Setup actions](src/observation_setup.blood) record requested toolchains. An unsatisfied runtime request or unsupported checkout blocks the job. A step proven inapplicable retains its condition witness and contributes no blocker. Missing, cyclic and unavailable [prerequisites](src/observation_needs.blood) block dependents. Direct reverse dependencies contribute to the obligation identity. An emitted build unit always has a declaration. Dependencies through omitted roots are preserved.

An optional measured `host_tools` map can satisfy a [setup version request](src/observation_toolchains.blood). The [matcher](src/observation_versions.blood) accepts numeric versions, wildcard suffixes, comparators, partial upper bounds, conjunctions and alternatives, the pinned Node LTS names, Rust stable and the Go prefix. It also reads small committed version files, including `.tool-versions`, `go.mod`, and Node's Volta or engines setting in `package.json`. Opaque blobs, unverified tools, architecture and distribution requirements stay blocked. Components greater than 9,007,199,254,740,990 are refused to keep upper bounds exact, even where the JavaScript reference would round them.

The environment digest binds the sorted, measured `tool=version` pairs used by runnable setup actions, including requests for a runner default. For example, a host with Node 24 can satisfy the 24 cell without satisfying the 22 cell in the same matrix. A tool used only by an excluded, blocked or foreign-platform check contributes nothing. With no bindings the original isolated environment digest is unchanged. The [comparison tests](src/observation_toolchains_tests.blood) check version matching, version files and complete check arrays against Smithers `766c75b6`.

The inventory treats `actions/cache/save` and `actions/download-artifact` as setup. It retains the original positions of subsequent steps and the exclusion witness for a skipped setup-only job. The pinned reference supplies no evidence of a downloaded artifact. Local execution therefore adds an [input guard](src/observation_artifacts_tests.blood). A job with a potentially active download and an otherwise runnable check cannot be dispatched from a plain Git checkout. A false step guard or fully inapplicable job needs no download. [Checkout observation](src/build_checkout.blood) and the explicit comparison host both request this stricter inspection. An independent execution host must also use `strict_inspection_of(tree, platform, tools, true)` before dispatch.

See [setup and dependency cases](src/observation_setup_tests.blood), [workflow applicability](src/observation_workflow_tests.blood), [inspection](src/observation_tests.blood), [tree](src/observation_git_tests.blood) and [language](src/languages_tests.blood) tests. A check declaration is data. No repository script runs during inspection.

### Opt in to local version probes

The distributed CLI runs no probes. To opt in, compile a trusted installation with [TOOLS.config.blood](../src/TOOLS.config.blood) returning `.Some(["/opt/ci/toolchain/bin"])` in place of `.None`. An explicit empty list means the host has no available tools. This policy belongs to the installed binary. The target repository, CLI arguments and environment cannot select programs. Attach and sync probe once before deriving a nonempty window. A read, a no-op sync or a replay of a completed operation needs no new measurements.

[Host discovery](src/host_tools.blood) uses the ten tool names and version arguments in Smithers `766c75b6`. It reads Java's stderr as well as stdout. Deno and uv can be supplied through the library map only. An installed compiler is evidence about its own version only. For example, seeing Rust or Python does not show that Cargo or pytest ran.

This host uses up to 32 explicit canonical directories and sequential probes instead of searching the inherited path in parallel. Use stable, administrator-controlled installations outside the checkout. Both the directories and executables must reject writes by group and other users. Each executable must be a regular, singly linked file with execute permission and no set-ID bits. The first present name controls resolution. A linked or otherwise ineligible file prevents fallback to a later directory. A missing program, failure, timeout (five seconds per program), truncated capture (16 KiB bound) or malformed output supplies no version.

Each probe starts with a fresh private working directory and home, a fixed argument and a replacement environment with the configured search path. Common package-manager downloads and update checks are disabled. This does not confine a malicious executable. Supply only trusted offline tools and enforce process and network isolation outside the adapter. A host using `ci.adapters.host_tools.detect(checkout, scratch, trusted)` directly must supply a fresh absolute scratch path under a private parent, outside the checkout.

A verifier must independently measure the execution toolchain. Pass that map to `observe_checkout_on`, `run_probe_on` or `ci.execution.runner.Options.host_tools`. Only the host can ensure that the engine actually uses those installations. A different measured version fails the frozen environment check even if both versions satisfy the declared range. The fixed comparison engine supplies no version map and cannot confirm a tool-bound plan.

Run the [installation test](test/host_tools.py) with a default binary and cached dependencies. It builds the configured variant in a private source copy and uses only synthetic version programs.

```sh
blood build --frozen --dev ci.main -o dist/smithers-ci
python3 packages/ci/adapters/test/host_tools.py dist/smithers-ci
```

### Reproduce the workflow comparisons offline

The [reference test](test/workflow_reference.ts) compares ten ordered result sets with the assertions in the Blood tests. It checks the source archive digest before loading Smithers, reads only the literal command table from `HostTools.ts`, and never updates recorded digests. It uses Bun 1.4.5 with an existing trusted dependency directory containing Effect 4.1.1 and YAML 2.9.1. No install or tool probe is part of this comparison.

From the repository root, set `SMITHERS` to the local Smithers repository and `REFERENCE_MODULES` to the absolute path of that prepared `node_modules` directory. Run in Bash with the pinned commit available locally.

```bash
set -eu -o pipefail
reference=$(mktemp -d)
trap 'rm -rf -- "$reference"' EXIT
revision=766c75b6bad0ace505a472ca32d95787de6c62c8
GIT_NO_LAZY_FETCH=1 git -C "$SMITHERS" archive "$revision" -- \
  packages/ci/src/{chain,inventory/Expression.ts} \
  packages/ci/src/adapters/{HostTools,LocalActions,Matrix,RootManifests,SetupActions,Toolchains,WorkflowScope,Workflows}.ts \
  | tar -xf - -C "$reference"
ln -s "$REFERENCE_MODULES" "$reference/node_modules"
bun --no-install --no-env-file packages/ci/adapters/test/workflow_reference.ts "$reference"
blood test --frozen --guard --engine native packages/ci/adapters/src/{observation*,host_tools}_tests.blood
```

## Convert authenticated measurement evidence

The [build adapter](src/build.blood) accepts a private synthesized workspace only when the engine explicitly confirms isolated discovery and returns no repository package files. Validate the engine's evidence with [decode_evidence](src/build_evidence.blood). Keep the private checkout under the host's control through dispatch.

1. Use the current pending request from `ci.chain.heads.schedule` or a fresh repair verification. Materialize its commit in a new private worktree. Call [`observe_checkout_on(repo, directory, oid, platform)`](src/build_checkout.blood) with the full commit ID and the same trusted engine platform used during derivation, such as `linux-x64` or `darwin-arm64`. The adapter verifies the detached checkout and reads its own tree. Keep the worktree private for the entire attempt.
2. Before dispatch, call `checkout_graph(state, key, demand, observation)`. It checks the active verifier, current epoch and tip, reconstructs the requested graph from the checkout and frozen obligations, and checks the platform and environment separately. Two architectures can produce the same graph. Use the returned graph even when a newer commit has arrived. An absent unit, a blocked workflow or a stale subject stops dispatch.
3. Supply the exact ordered `//:<unit>` patterns to the authenticated engine. A fresh request requires a cold run. Call `measure_checkout(state, key, demand, issuer, evidence, observation)` with the latest state. It repeats the binding checks and requires the local target labels, so a matching suffix from another package cannot stand in for the requested work. Persist the lookup records before delivering the answer to the chain reducer.
4. The independent chain checker decides promotion. A reused row needs an unrevoked producer in the same trust scope for the exact unit, observed input digest, action key and output digest. A failed run and a reconciliation probe identify the same sorted set of failing units.

The three-argument `observe_checkout` is for plans explicitly inspected as `local`. It refuses required OS-specific runners so a missing platform cannot silently drop their units. The host owns physical platform selection, engine authentication, execution isolation and the association between the response and this checkout. A platform string or graph digest alone proves none of these.

[Lower-level projections](src/build_replies.blood) accept a trusted input map via `measure_observed`. The diagnostic `measurement` path can retain disagreeing engine inputs for the checker. If an engine input coincides with a planned value without an independent observation, issuing a measurement fails with `Error.Lost`. Direct callers of `proof_of` also get an encoding refusal for an ambiguous match or a foreign label aliasing a planned unit. These helpers do not verify a checkout. Missing outputs and missing witnesses have distinct constant digests.

[The optional checkout runner](../execution/runner/README.md) connects these helpers to the durable verifier. Pass the observed generation to `measure_checkout` when present. Use `pending_records` only after joining the request to the current verifier and checking its outbox entry.

### Execution attempts

Use [the execution tap](src/build_tap.blood) inside a trusted engine. Keep one tap per run. Record lookups and publications under their actual resolved keys. Record a discarded failed or cancelled attempt before retrying, and report concrete failure exits with `exited`. Calling `of` snapshots that label's history, including the terminal attempt. The final duration is the report total less the earlier durations, floored at zero.

```blood
let tap = ci.adapters.build.execution_tap()
tap.looked_up(row.label, .Miss, resolved_key)
tap.discarded(row.label, .Failed, .Some(17), 2.0)
tap.stored(row.label, resolved_key, ci.adapters.build.tap_output(output)?)
row.evidence = .Some(tap.of(row))
let summary = ci.adapters.build.ExecutionSummary {
    verb: "test", ok: true, results: [move row], cache_reads: .Some(1),
}
let run = ci.adapters.build.attest(session, request, false, summary, patterns, receipt)?
```

Here `row` is a settled `TargetReport`, and `request`, `output` and `receipt` are the original JSON values. [The ledger](src/build_ledger.blood) resolves dependency keys across the whole summary, preserves missing dependencies as null in the input digest and emits ordered lookup records. It rejects contradictory evidence before returning. In this example the proof still carries `[Fail, Pass]`, so the independent checker refuses a clean result.

The host supplies any authenticated cache witness digest to `tap_output`. This library does not decode sealed store wrappers, run package scripts, decide retries or establish trust. [Engine payload hashing](src/build_digest.blood) follows JavaScript integer-key enumeration and refuses ambiguous `__proto__` members. Proof hashing retains the chain serializer.

An omitted target `attempts` list preserves legacy status-only projection. A present list must be nonempty, numbered from one, and agree with the settled status. The `exitCode` member is required and can be null when no exit was observed. A fresh pass requires zero. A failure requires a nonzero or unknown exit. Cancellations become infrastructure tries and skips contribute no try. The last exit reaches the proof, with one for an unknown failure and zero otherwise.

[The offline oracle](test/stage7_reference.py) verifies the checksums from [Stage 7 at 1737ced2](https://github.com/smithersai/smithers/tree/1737ced2cff41827520e37a5a20c4cef7bb518ce/packages/ci) before extracting pure TypeScript functions. Run the two commands in its header with a local copy of the listed sources. [Synthetic vectors](test/stage7_vectors.ts) cover [225 retry histories](src/build_attempt_tests.blood), warm and cold proof IDs, the seven cache paths and a [six-target ledger](src/build_ledger_tests.blood). They use plain JSON outputs and exercise no repository execution, external authority or signing.

### Cache evidence

`decode_evidence` accepts the engine's optional integer `cacheReads`. Historical evidence without a count can be decoded. A fresh request or a cold probe requires affirmative `cold: true`, `cacheReads: 0`, no reuse and no hit or miss. The direct proof projection sets `fresh` only when the request and the evidence both qualify. The measurement APIs refuse an unmeasured fresh request before issuing an answer. A warm run cannot claim a cold bypass. A stored publication requires an actual output. Both a fenced publication and a refusal to store require a reason and its fingerprint. The lookup outcome describes the read, independently of whether publication was fenced.

Use `lookup_records(evidence, context, obligation_of)?` with the generation observed when the host started the run. The call is fallible and requires internally consistent evidence. Bind each output by the exact target label. An expected reuse with cause `not_reused` supplies a non-catastrophic unexpected-miss signal. A deliberate bypass, a first run or changed inputs supply none. The [reference vectors](src/build_tests.blood) exercise 32 combinations from [Build.ts at ab9230be](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/adapters/Build.ts).

The [recorder](src/recorder.blood) interprets a transcript from a trusted sensor. Supply a real VM guard result separately. Relative trace paths require an absolute POSIX working directory. Unknown, incomplete and out-of-scope observations cannot establish confinement.

The host must authenticate the evidence and supply the authoritative line state. The adapters do not launch a sensor or turn on CLI promotion. [Proof migration](../journal/README.md) explains how to handle older stored proofs.

See [measurement through the verifier](src/build_checkout_tests.blood), [private checkouts](src/git_checkout_tests.blood), [reuse and input provenance](src/build_provenance_tests.blood), [proof and lookup tests](src/build_tests.blood), [evidence validation](src/build_validation_tests.blood) and [recorder fixtures](src/recorder_tests.blood). The tests cover both complete and mixed evidence, invalid cache receipts and unobserved reads.

## Probe a failure in isolation

Provide a trusted [ProbeEngine](src/build_probe.blood) layer. Call `run_probe_on(state, request, issuer, repo, directory, platform)` with the accepted state, the exact outstanding request from the journal, an authorized issuer, the private mirror, a fresh sibling directory and the trusted engine platform. The earlier `run_probe` form selects only `local`. It reconstructs the pending key, predicate, commit and ordered tree edits before materialization. It also checks the current graph against the accepted tip.

A normal probe rebuilds the historically frozen graph from a clean detached checkout. A [counterfactual](src/git_probe.blood) starts at the named base, applies each requested change, then reverts each requested change. A merge uses its first parent as the mainline. The adapter replans from the resulting staged tree under the line’s obligations. The engine receives the tree ID, directory, platform, graph and every target. It must use the trusted synthesized workspace, run cold, authenticate the response and return `.None` if any of these guarantees is unavailable.

An unplannable or blocked graph, conflicting tree, missing engine result, missing read count, warm hit, mixed retry history, skipped or missing target, or contradictory verdict yields `infra`. It assigns no blame. Dispose of the private directory after each call, including failures. These adapters never edit the original checkout or publish refs.

[Git regressions](src/git_probe_tests.blood) compare resulting trees to real commit trees. [Probe regressions](src/build_probe_tests.blood) exercise the entire request, private checkout, test interpreter and incident reducer. The interpreter inspects fixture files and never evaluates repository code.

## GitHub branch settlement

The optional [GitHub adapter](github/GITHUB.md) separates REST request construction, read-after-write reconciliation and proof authorization. The host must inject the transport and authority. Local inspection installs neither.
