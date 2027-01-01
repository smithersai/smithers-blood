# Code Mode for CI reports

The Blood CLI validates a Smithers CI plan and passes a read-only projection to a pluggable interpreter. The default provider uses Anomaly’s `@opencode/codemode` 2.7.0, Effect 4.1.0 and PsychoScript 0.22.0. Bun runs the trusted bridge. Only `CodeMode.make(...).execute(source)` interprets guest code.

Blood callers can reuse `codemode.prepare(json)` for several questions. Read its validated rows with `prepared.projection()` or submit a program with `prepared.ask(code)` under the chosen `Runtime` layer. The host chooses whether excluded rows are available when it prepares the report. Each call still enforces the program and response bounds. Use [typed chains](../chain/cli/README.md) for durable replay. The [agent cell runtime](../../README.md#run-blood-code-mode) executes Blood programs in a separate container.

## Install the default provider

Use a trusted installation directory separate from the repository being analyzed. From the Smithers Blood checkout, with Bun 1.4.5 or a compatible release already on PATH, run

```sh
runtime="$(mktemp -d)"
cp packages/codemode/provider/{provider.mjs,package.json,bun.lock} "$runtime/"
(cd "$runtime" && bun install --frozen-lockfile --ignore-scripts)
python3 packages/codemode/check-provider.py /absolute/path/to/smithers-ci "$runtime"
python3 packages/codemode/check-boundary.py /absolute/path/to/smithers-ci
python3 packages/codemode/check-suite.py /absolute/path/to/smithers-ci "$runtime"
```

The boundary test uses a temporary transport that treats the program as data. It checks exact byte limits, invalid Unicode, projection and error exits. The provider smoke test runs the installed interpreter on temporary plans and checks the missing-provider failure. To compare every page and a lookup per page against a real OpenCode report, pass its path as a third argument to `check-provider.py`. No dependencies are installed by the CLI. Run the same test with the combined Smithers Blood binary if using that entry point.

## Query a plan

Provide a JSON report produced by `smithers-ci opencode --base REF`. An explicit `--runtime DIR` selects the trusted **installation directory** containing the bridge and its own node_modules. If omitted the CLI uses `codemode/` beside the executable. Never select a directory supplied by the guest or by an untrusted checkout.

```sh
smithers-ci codemode --runtime "$runtime" --report plan.json \
  --code 'return await tools.ci.summary({})'

smithers-ci codemode --runtime "$runtime" --report plan.json \
  --code 'const rows = await tools.ci.selected({offset: 0, limit: 20}); return rows.map(r => r.file)'
```

Look up a repository-relative test path with the exact spelling recorded in the plan.

```sh
smithers-ci codemode --runtime "$runtime" --report plan.json \
  --code 'return await tools.ci.explain({file: "packages/core/test/plugin/warming.test.ts"})'
```

By default the host sends only selected rows to the provider. An unknown path and an excluded path both return `null`. To make excluded paths visible to this invocation, pass `--include-excluded` on the command line.

```sh
smithers-ci codemode --runtime "$runtime" --report plan.json --include-excluded \
  --code 'return await tools.ci.explain({file: "packages/ai/test/adapter.test.ts"})'

smithers-ci codemode --runtime "$runtime" --report plan.json --include-excluded \
  --code 'return await tools.ci.excluded({offset: 0, limit: 20})'
```

| Tool | Result |
| --- | --- |
| `ci.summary({})` | Commit, base, total test count and selected count |
| `ci.selected({offset, limit})` | Selected rows in report order |
| `ci.explain({file})` | One visible row with its recorded `run` decision, or `null` |
| `ci.excluded({offset, limit})` | Excluded rows in report order, available only with the host flag |

Each row includes `file`, `project`, `distance`, `score` and `reason`. The reasons come directly from the plan. Selected rows have `edited`, `mandatory` or `flagged`. Excluded rows have `predicted-skip`. The decision describes selection and says nothing about a test outcome. Lookups preserve case, whitespace and Unicode spelling. Both page tools start at offset zero and default to 50 rows. Supply an integer limit from 1 through 100. An offset past the last row returns an empty array.

A program cannot expand the host projection. The guest receives no report path and has no filesystem, network, shell or CI mutation tool.

The report must be a regular UTF-8 file up to 16 MiB, with unique test file names and consistent counts. File names are relative paths inside the declared project. Keep Unicode, whitespace and line breaks in names as supplied by Git. Repeated plan or decision keys, unpaired surrogates, NUL in paths and inconsistent decisions are rejected before the provider runs. Only edited tests have distance zero. Edited, mandatory and flagged rows must run. Predicted skips must have `run: false`.

The program limit is 64 KiB. The default runtime allows two seconds of guest execution, 32 tool calls and 64 KiB of retained output. The host sets a ten-second process deadline and rejects result documents larger than 256 KiB. These limits do not impose an OS memory quota.

Success writes the Code Mode JSON result and exits 0. Guest failures write the diagnostic JSON and exit 1. Bad input, a missing dependency, failed transport or invalid response exits 2. Check the installed versions and repeat the locked install in a fresh directory if the provider cannot start. For upgrades, switch the trusted directory only after the smoke test passes. Remove the temporary provider directory when finished. No database migration is involved.

## Inspect batch history

Build a [coverage report](../../docs/opencode.md#audit-coverage-across-runs) from one or more compatible runs. Use the resulting `coverage.json` as the report. Keep the original JSONL and Bun logs separately.

```sh
smithers-ci codemode --runtime "$runtime" --report coverage.json \
  --code 'return await tools.ci.history({file:"packages/core/test/plugin/warming.test.ts"})'
smithers-ci codemode --runtime "$runtime" --report coverage.json --include-excluded \
  --code 'const page = await tools.ci.batches({offset:0,limit:100}); return page.filter(b => b.exitCode !== 0)'
```

`ci.batches` returns one page in recorded order. Increase the offset by the page length until the next page is empty. `ci.history` returns every visible attempt for one exact file path. A hidden or unknown file returns `null`. A visible file waiting for its audit returns `[]`. Each item includes the report number, phase, package, exit code and batch size. All files in one process share its exit code. Look in the Bun log for individual results.

By default, only selected attempts cross the host boundary. `--include-excluded` also sends omitted rows and their audit memberships to the chosen provider. The host checks ownership, report order, unique contributions, package completeness and derived outcome totals. The provider receives no raw logs, elapsed times or unrecognized fields. `codemode.batches` and `codemode.history` provide the same read operations to native Blood consumers.

Run `python3 packages/codemode/test/history.py /absolute/path/to/smithers-ci "$runtime"` to check the installed tools, including a replay with the runtime unavailable. Use a fresh copy of the provider bridge from this revision when upgrading an installation.

## Resume a list of queries

Both installed commands support [typed chains](../chain/cli/README.md). Supply a saved report, a private journal path and a JSON query list. The normal command resumes with the next unsettled read. Use `--replay-only` to require a complete journal and prevent provider dispatch.

## Inspect an OpenCode Blood run

Use a saved [OpenCode ai report](../../docs/opencode.md#check-the-pure-ai-package). For the [http.Client profile](../../docs/opencode.md#check-the-httpclient-library), supply the package cache only when producing the original report. The offline reader accepts a changed `package.lock` only with a lock digest and conservative selection. Neither manifest nor lock counts toward the source file total. The tools for Blood operate on individual test names. The Bun tools above operate on files. The host selects the tools from the validated report.

```sh
smithers-ci opencode blood --base HEAD^1 > ai.json
smithers-ci codemode --runtime "$runtime" --report ai.json \
  --code 'return await tools.ci.summary({})'

smithers-ci codemode --runtime "$runtime" --report ai.json --code '
  const page = await tools.ci.tests({limit: 10})
  const first = await tools.ci.test({target: page[0].target})
  return [first.status, first.reason, first.distance]
'
```

| Tool | What it returns |
| --- | --- |
| `ci.summary({})` | Commit, optional base, package root, source-file count, test count and native totals. A preview has null execution counts. |
| `ci.tests({offset, limit})` | A ranked page of tests. Offset starts at zero. The default limit is 50, with a maximum of 100. |
| `ci.test({target})` | One exact `path#qualified-name` match or null. Slashes inside the test name are significant. |

A test status is `unrun`, `passed` or `failed`. The reason is `full-package` when the command had no base. For a comparison, `edited` marks a direct input, `reachable` marks a compiler dependency, `conservative` marks a required test with uncertain impact and `retained` marks other tests kept in scope. A manifest or lock change can force conservative coverage even when every import resolves. All tests stay scheduled. The host rejects `--include-excluded` on Blood results.

The host matches candidates to decisions, checks their order, checks failure identities against the same list and verifies the counts. It exposes no compiler outline, trace history or test output to the guest. Consistency checks cannot authenticate an external report. Treat scores as rankings and keep the original run evidence.

Use `codemode.project_plan(json)` for the validated projection without executing any guest code. For Blood reports, its `suite` retains the optional package lock digest and [recorded catalog identity](../../docs/opencode.md#check-the-httpclient-library). Omission means unrecorded. These fields go to the chosen runtime provider. The bundled guest summary continues to expose only the fields listed above.

The [offline report](../../docs/opencode.md#explore-the-tests-offline) uses this same function and provides a ready-to-copy `tools.ci.test` query for each test. Run it against the original JSON.

For an alternate provider, check `request.report.suite` first. Use its optional `base` and native counts, `codemode.tests(report, offset, limit)` and `codemode.test_for(report, target)`. The file-only `selected` helper returns `WrongReport` for these inputs.

## Embed without host grants

Use `Dep { name: "codemode" }` and, for typed queries, `Dep { name: "chain.codemode" }` in a package with `caps: []`. The following consumer uses a deterministic provider. Blood checks the returned tool and value against the report. No Bun installation, bridge or process is involved.

```blood
namespace report_reader;

priv layer Offline: codemode.Runtime {
    fn execute(request: codemode.Request) -> str fails { codemode.Error } {
        if request.code != "return await tools.ci.summary({})" { fail codemode.Error.InvalidProgram }
        if request.report.excluded.is_some() { fail codemode.Error.InvalidReport }
        r#"{"ok":true,"value":{"commit":"new","base":"old","total":0,"selected":0},"toolCalls":[{"name":"ci.summary"}]}"#
    }
}

pub fn summary() -> std.json.Value fails { codemode.Error } {
    let input = r#"{"commit":"new","base":"old","total":0,"selected":0,"decisions":[]}"#
    provide { Offline } { smithers.chain.ci.query(input, .Summary)? }
}
```

To run the installed interpreter, the host must grant and supply environment and process access when providing `codemode.Runtime.Anomaly(dir)`. Applications embedding the argument parser also need `Dep { name: "codemode.cli", caps: [.Env, .Process] }`. The public call stays `codemode.cli(args)`. That function additionally needs filesystem and standard I/O services from its caller. Both shipped binaries select Anomaly by default.

Run `python3 -B packages/codemode/test/consumer.py` to compile this example in isolation and confirm that wiring Anomaly into a package with no grants fails at compile time.

## Supply another provider

Implement the Blood `codemode.Runtime` service in a layer and provide it around `codemode.query(report_json, source)`. Its `execute(request)` receives typed `code` and `report` fields. Existing two-argument calls omit excluded rows. A host can call `codemode.query(report_json, source, true)` to supply `report.excluded`. The field is absent on the default wire and an empty array on authorized plans without exclusions.

Use the pure helpers `codemode.selected(report)`, `codemode.excluded(report, offset, limit)` and `codemode.explain(report, file)` for the same lookup and paging behavior. Unavailable exclusions fail with `QueryError.ExcludedUnavailable`. Invalid pages fail with `QueryError.InvalidPage`. See the [injected lookup tests](src/queries_tests.blood).

Return a single JSON document with a boolean `ok`, `toolCalls` array and either `value` or a diagnostic `error` containing `kind`. A successful `value` may be JSON null. Tool calls need a nonempty `name`. Optional `logs` and diagnostic `suggestions` contain strings. Each warning is a diagnostic. `truncated` is a boolean. Send valid UTF-8 and unique keys on the envelope, calls, diagnostics and locations. The CLI preserves the original result bytes, including provider extensions, and adds a final newline. Return a typed transport failure if the provider is unavailable. The CLI never switches providers on error. See the injected layer in `src/runtime_tests.blood` for a provider that requires no host effects.
