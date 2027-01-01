# Replayable chains

`smithers.chain` is a Blood port of the offline orchestration path in
[`@smthrs/chain`](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/chain).
An author supplies a program. A runner requests one call at a time. The chain
checks its catalog, asks for authorization, records the result and resumes
from that record on the next run.

| Package | Namespace | Authority requested from the host |
| --- | --- | --- |
| `chain` | `smithers.chain` | None. All six services are explicit. |
| `chain.sqlite` | `smithers.chain.sqlite` | Filesystem and the existing `database` package's SQLite FFI |
| [`chain.cli`](cli/README.md) | `smithers.chain.cli` | Installed commands for typed queries and provider-free replay through private SQLite |
| `chain.codemode` | `smithers.chain.ci` | None. Takes a [Code Mode provider](../codemode/README.md#embed-without-host-grants) from the host. |

The optional packages are separate workspace members. Adding `Dep { name: "chain" }`
does not install a database, select a provider or start a process.

## Run a data-only chain

This example author is a test double. The catalog is empty and the handler
is unavailable, so the explicit allow-all policy can only reach the mock author.

```blood
namespace local_chain;

priv fn example() -> smithers.chain.RunResult fails { smithers.chain.Error } {
    let plan = smithers.chain.Program { finish: .Done { value: .Str { value: "ready" } } }
    provide { smithers.chain.Journal.Memory([]), smithers.chain.Author.Mock([smithers.chain.flow(plan)]),
        smithers.chain.ScriptRunner.Json, smithers.chain.Steering.Memory([]),
        smithers.chain.Handler.Unavailable, smithers.chain.Authorize.AllowAll } {
        smithers.chain.run(smithers.chain.Options { goal: "example" }, smithers.chain.catalog())?
    }
}
```

`flow` wraps a program in one fenced `flow` block. `ScriptRunner.Json` accepts
only data. A program has ordered `calls` with a name and JSON payload, and a
`finish` of `Done`, `Reply`, `Results`, `To`, `Authored` or `Park`. For example,
a host that implements a read-only `lookup` entry can authorize this program.

```json
{"calls":[{"name":"lookup","payload":{"key":"a"}}],"finish":{"_tag":"Reply","index":0}}
```

`Reply` takes the zero-based result of one call. `Results` returns them all.
`To` carries a successor's program text. `Authored` selects a successful
`author` reply as the successor. `Park` records a terminal reason. A custom
`ScriptRunner.step` must deterministically reproduce the same next step from
the same source and preceding replies. Keep all external effects in the
handler. The package includes no JavaScript evaluator, model client,
registry loader or automatic worker launcher.

## Bind authority and resume

* `catalog(entries)` snapshots declarations. The last binding for a name
  wins. The chain reserves `author` and checks `model:call:author` before
  each live author attempt. `with_system` appends the journaled `sys/now`
  and `sys/random` declarations. The host supplies their implementations.
* `Authorize.Rules` uses `smithers.capability` patterns. Missing claims ask
  for `*`. An explicit empty vector declares no external authority and
  skips the policy check. Unknown claims ask for approval. A partial deny
  or ask can restrict a broader grant. An individual denial takes precedence
  over a pending approval on another claim. The handler must constrain
  actual operations to its trusted declaration and validate each payload.
* `Handler.invoke` receives the selected entry, a JSON copy, the stable
  `(chain, link, ordinal)` slot and the full call key. The key includes the
  script and declaration digests. Use an explicit nonempty entry digest
  when changes to behavior require a new identity. The host owns the
  binding between that digest and the implementation.
* `ApprovalWait` leaves the link open. Mount updated grants and call
  `run` again with the same journal. A script's `Park`, including
  `Park(approval)`, is terminal. Only live calls consult the policy.
  Restrict journal access separately, since a reader can see stored
  outcomes, prompts, steering, inputs and failure details.
* The start record binds the goal and canonical envelope to the scope.
  Put any other identity needed for terminal replay into `Options.envelope`.
  A completed chain returns its recorded result without executing or
  reauthorizing prior work. An unfinished link checks its settled calls
  against name, payload, ordinal, script and declaration before reuse.
  A shape rejection is durable before its optional raw-text marker.
* For an interrupted handler with an unknown result, fail with
  `Error.code = .Interrupted`. A known completed response can set
  `Invocation.interrupted`. With `Entry.settle_on_interrupt` the chain
  records the success or refusal before propagating interruption. An
  approval request stays open. The host owns signaling, waiting for
  completion and any external idempotency. A crash after an effect but
  before its receipt can repeat that effect. Serialize writers per tree.
* Steering is cumulative within a link. The host can use the boundary
  passed to `Steering.drain` for an idempotent queue. A recorded drain
  survives author failure. A process crash between queue removal and
  the journal append requires host-side recovery.

`subchains(entries, SubChains {})` enables a local child continuation using
the same journal, author, runner, handler and policy. Its `agent` call
requires `proc:spawn:agent` for wire compatibility. This code never launches
a process. Payloads carry `goal` and optional string-array `context`. Child
scopes are derived from the parent slot, for example `review/1.0`. A root
cannot use a slash or a derived numeric segment. A child never drains root
steering. Approval bubbles up through the open parent slot. A child's
terminal outcome becomes ordinary result data.

Defaults are 32 links and 64 calls per link. The tree's total call budget
defaults to their product. Descendants share that budget, including all
in-flight ancestor calls. Child depth defaults to four and is capped at 16
in this implementation. Script text is limited to 1 MiB. Raw author replies
and individual journal records are limited to 16 MiB each. Canonical
values use the workspace encoder's bounds of 128 levels, 100,000 values
and 4 MiB of output. Duplicate object members and unpaired surrogates are
refused. The validator also rejects impossible histories, including a
success after fuel exhaustion or an attempt to abandon a staged successor.

## Persist the journal

A `Journal` supplies an ordered snapshot and atomic append at the expected
global position. `Journal.Stored` maps those operations to an `EventStore`
of UTF-8 JSON strings. After a conflict the chain retries only an unchanged
prefix extended by unrelated scopes. Ambiguous writes require a new run.

For SQLite, create a private regular file in a trusted directory, call
`smithers.chain.sqlite.initialize(path)?` and provide
`smithers.chain.sqlite.Store(path.clone())` together with
`smithers.chain.Journal.Stored`. The host supplies `std.sys.Fs`,
`smithers.sqlite.Native`, `std.Unsafe` and `std.mem.Arena`. See
[the external consumer](test/reader.blood.in) and [its manifest](test/provider.py).
The host owns permissions, backups and retention.

Each write checks the ordered prefix and its head inside `BEGIN IMMEDIATE`.
The event insert and head advance commit together. Direct
`put_once(path, position, record)` acknowledges a byte-identical retry at
its original position. The journal adapter reports that race as a conflict
so a concurrent writer cannot assume ownership. The store limits a log
to 65,536 records and 64 MiB of record text. Full prefix validation on
each append favors short workflows. The digest chain detects accidental
corruption. A party with write access to the database can replace the
whole log, and a restored older copy needs an external freshness check.

## Inspect saved OpenCode reports

`smithers.chain.ci.run(report, queries, options)` needs a journal, an
authorization service and a host-selected `codemode.Runtime`. Pass the
report text and a vector of typed queries. The start envelope binds the
exact report bytes, ordered query program and caller envelope. The
deterministic mock author still passes the normal author gate. Grant
`smithers.chain.author_capability` and the exact report claim returned
by `smithers.chain.ci.capability(report)`.

For repeated reads, call `smithers.chain.ci.prepare(report)` once. Its result binds the original bytes to a validated selection. Use `prepared.capability()` to grant the read, `prepared.answers(queries)` for the canonical values and `prepared.run(queries, options)` for execution. The raw `run` entry point uses the same preparation and refuses a malformed report before appending events. A changed private field changes the claim even when the visible rows match. A complete journal replays across either entry point.

| Query | Result |
| --- | --- |
| `.Summary` | File selection counts or Blood suite counts |
| `.Selected { offset, limit }` | Selected Bun files in report order |
| `.Explain { file }` | Exact selected file or null |
| `.Tests { offset, limit }` | Ranked Blood tests with status |
| `.Test { target }` | Exact Blood target or null |

Pages default to 50 rows and allow 1–100. The only source generated for
the interpreter is a single fixed tool call with JSON-encoded parameters.
No caller can supply source, a runtime directory or an exclusion flag
through a query. The existing [Code Mode bridge](../codemode/README.md)
validates and projects the report before provider dispatch. The adapter
requires one matching successful, untruncated tool receipt and compares
the full returned value with the projected data before settlement.
Transport failures or mismatches leave the call unsettled. These checks
say nothing about the authenticity of the original report or whether a
selected test actually ran.

To run the offline demonstration, choose an already installed trusted
Anomaly provider directory outside the inspected repository. Use a
trusted Bun installation on PATH. The consumer builds in a temporary
workspace, uses private temporary journals and accepts no program text.
Omit the report paths to use a small synthetic file selection.

```sh
python3 packages/chain/test/provider.py "$runtime" "$bun_report" "$blood_report"
```

The demonstration compares every visible page and exact lookups with
an independent Python projection. It checks a missing provider, a restart
before terminal commit, a terminal replay without the provider and
reordered-query refusal. The default 64-call link budget applies.

## Verify

```sh
blood check --all-errors packages/chain
blood lint packages/chain
blood test --guard --engine native --all-reaching packages/chain
blood test --asan --engine native --all-reaching packages/chain
```

[The reference harness](test/reference.py) reads pinned TypeScript using
`git show` and emits a Bun program using the upstream chain, schemas,
memory journal and subchain implementation. It injects the same offline
JSON runner and synthetic ports as the native tests. It excludes upstream
JavaScript execution. From an environment with Bun and Effect 4.1.1
already available, point `smithers` at a local checkout containing the
pinned commit and `blood_repo` at this workspace.

```sh
set -o pipefail
oracle="$blood_repo/packages/chain/test/reference.py"
bun --no-install --no-env-file -e "$(python3 "$oracle" "$smithers")" | python3 "$oracle" --check
```

The comparison covers 21 complete event, outcome and external-work traces,
the child contract digest and all 11 cut points of a nested-author run.
