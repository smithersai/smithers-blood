# Bloody Smithers CI

For an OpenCode pull request, start with [the selector](../../docs/opencode.md). It ranks Bun tests, shows the reason for each choice and can run the selection. A passing selection does not certify the entire commit.

For workspace scripts and file checks, [plan the affected checks](WORKSPACE.md) from a manifest snapshot and all changed paths. Shared configuration widens the result to the full check.

For a local Git branch, start with [the factory CLI](local/CLI.md). It inspects the committed tree and records its history in a private directory. `check --unsafe` previews the decision and exits 3 when no tests ran. An unconfigured `verify` reports `build_unavailable`.

To see the CLI actually measure a commit, run the [trusted comparison demo](../../examples/ci/comparison/README.md). Its [Blood runner](local/CHECK.md) accepts two known fixture commits. The demo exercises a real pass, a real failure and recovery after two interrupted writes.

The local CLI reads [journal positions](journal/README.md) alongside the decisions for each line. A host applying a fenced repair supplies the receipt to [the local projection](local/RECORDS.md) so a tip-only drop can be observed before the next commit.

For an isolated recheck, the [runner](execution/runner/README.md) allocates private cache directories. The [execution ledger](adapters/README.md) checks the original attempts and measured cache reads before accepting a cold result. [Explicit receipts](execution/explicit/README.md) record that evidence in version 2 and preserve historical version 1 reads.

For a recorded Smithers replay, use [`smithers-ci replay timing --text`](report/TIMING.md) to check whether the baseline and normal modes ran comparable work. Incomplete coverage still shows observed times. It cannot justify a speedup claim.

To explain one failure from saved streams or a build transcript, use [`smithers-ci replay reason`](REPLAY.md). It emits one JSON diagnostic without running the recorded command.

## Follow one check

The [real comparison test](execution/explicit/src/engine_tests.blood) creates two commits in a private fixture. A native tool compares two files at the first commit. The verifier accepts the proof. The next commit changes one file. Its failure opens an incident and leaves the safe head on the original commit. The [speculative tests](execution/explicit/src/audit_tests.blood) replay each combination of tool and outcome without moving a head or starting a repair. Each case owns a temporary repository and a fresh journal. The [measurement view](local/README.md#show-actual-attempts) keeps the audit result separate from the proof that established the safe head.

Run these from the workspace root with Blood 0.0.30, Git, Clang and SQLite. The comparison tests use local `/usr/bin/cmp` and `/usr/bin/diff`. They inspect their own fixture manifests as data and execute only the approved native binaries.

```sh
blood pkg fetch
blood check --frozen
blood test --guard --engine native packages/ci/execution/explicit
blood test --guard --engine native packages/ci/api packages/ci/local
```

## Assemble a host in Blood

| Responsibility | Package and example | Boundary |
| --- | --- | --- |
| Admit a request | [20 typed client methods](api/CLIENT.md), [HTTP and SSE](api/HTTP.md), [MCP](api/README.md) | The host authenticates the caller and grants scopes. |
| Commit one command | [Factory commands](factory/README.md), [local SQLite](local/README.md) | Reuse the same key and body after an uncertain response. Only first acceptance can dispatch. |
| Observe the checkout | [Private Git adapter](adapters/README.md), [durable derivation](execution/host/DERIVE.md) | Inspect a named commit. Never infer the plan from the caller's working tree. |
| Decide what to run | [Classifier and proof rules](chain/README.md), [plugin host](execution/PLUGINS.md) | Requirements and blocked checks remain visible even when the classifier selects fewer units. |
| Measure | [Checkout runner](execution/runner/README.md), [comparison engine](execution/explicit/README.md) | Supply a reviewed permit and an isolated host. The comparison engine supports one unit. |
| Decide whether to advance | [Verifier](execution/VERIFY.md), [audit](execution/runner/README.md#audit-one-revision) | The verifier can promote after admission. The audit can only report the check. |
| Reconcile | [Cache](execution/host/CACHE.md), [repair](execution/host/REPAIR.md), [private refs](execution/refs/README.md) | A host owns leases, quarantine and the private mirror. No public branch is changed by the examples. |
| Recover | [Journal](journal/README.md) | A claim without a settled result needs reconciliation. Blindly running the command again could repeat a side effect. |

The optional execution packages compose through Blood services and layers. Importing them starts no worker or listener. The CLI does not install them as default authority. A production deployment still needs isolated general-purpose execution, an authenticated proof issuer, a provider and operational recovery policy.

The reference for these factory contracts is [Smithers `ab9230be`](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci). See [package coverage](../../PORTING.md) for the broader migration.
