# OpenCode CI in Blood

The reference is the [Smithers file command at 6f2a69c](https://github.com/smithersai/smithers/blob/6f2a69ca1f9d6b22fee783c7ac08813bc5257c51/packages/ci/src/predictive/FileTestCommand.ts), with the OpenCode wrapper, trained model and decision threshold from the December 31 replay. The local model contains 262 training changes and 6,667 observations. The ranking score is time-dependent and is not a calibrated promise about a new pull request.

## Minimal API used by the experiment

| TypeScript call or effect | Blood implementation | Contract used here |
| --- | --- | --- |
| `parsePredictArgs` | [ci.parse_predict_args](../packages/ci/src/options.blood) | `opencode` or `predict bun`, base, package directories, score cutoff, run, audit, model and JSON |
| `defaultPredictiveConfig`, `PredictiveConfig`, `Schema.decodeUnknownSync`, `killSwitchActive` | [Blood workspace](../packages/ci/src/WORKSPACE.config.blood) and [packages](../packages/ci/src/PACKAGE.config.blood) | Typed, compiled defaults, mandatory rules and environment switches |
| `split(env).short`, `fileTestHost.read/execute` | [platform-bun](../packages/platform-bun/src/host.blood), [checkout](../packages/ci/src/checkout.blood) | Filter process environment, capture Git, invoke Bun with explicit argv and cwd |
| `fileTestCommand`, `checkout`, `scripts` | [ci.file_test_command](../packages/ci/src/main.blood), [scripts](../packages/ci/src/scripts.blood) | Resolve both OIDs, include unstaged and untracked changes, restrict to supported package scripts |
| `bunGraph`, `affected`, import fingerprint/cache | [ci.graph.discover_cached](../packages/ci/src/graph.blood) | Cache literal import syntax by content and resolve edges anew. Breadth-first reverse distance, with edited = 0 and unreachable = −1 |
| `fileChange`, `selectFileTests`, `isMandatoryTarget`, `matchesPattern` | [ci.select_file_tests](../packages/ci/src/selection.blood), [targets](../packages/targets/src/analysis.blood) | One decision per eligible file. Precedence is edited, mandatory, threshold, predicted skip |
| `sealVerifiedModel`, `HistoryIndex.fromSummary/extract`, `structuralPrior`, `predictVector`, `sigmoid` | [model and inference](../packages/ci/src/scoring.blood), [history](../packages/ci/src/scoring_history.blood) | Verify the pinned file digest, decode model v2, extract 51 features and blend boosted trees with structural odds. No runtime training |
| `runBatches`, `Promise.allSettled` | [flows.run](../packages/flows/src/bun.blood) and [flows.execute](../packages/flows/src/flows.blood) | At most three concurrent packages, serial argument batches per package, independent audit, JSON stdout and test logs on stderr |
| `S.Workspace`, `S.Cache`, `S.Runtime.Bun`, `S.PackageManager.BunPackages`, `S.Npm.NodeModules`, `S.Host`, `S.Sandboxes`, `S.Sandbox.None` | [smithers.build.open](../packages/build/src/host.blood) and [workspace config](../packages/build-cli/src/WORKSPACE.config.blood) | Identify the workspace, host tooling, dependency inputs, local cache, execution isolation and runtime |
| `S.Package`, `S.Bun.Test`, `S.file` | [targets.bun.Test](../packages/targets/src/bun.blood), [package config](../packages/build-cli/src/PACKAGE.config.blood) and [Session.plan/run](../packages/build/src/build.blood) | Eight explicit source and test file pairs, `--only-failures` and a distinct result key for each pair |

The mapping above describes the OpenCode wrapper. In this build, `predict bun` and `opencode` both use its model, package scripts and explicit base. The generic upstream command also supported an omitted model, a default base and other script policies.

The original portable wrapper never imported `@smthrs/flows` directly. The Blood runner uses the [flows](../packages/flows) package for the two execution phases. Jest, offline model training, web artifact restoration and the historical job simulator are separate from this Bun command.

The [mandatory policy](../packages/ci/src/options.blood) accepts the upstream explicit flag, tags, rule names and target patterns. The [default label patterns](../packages/ci/src/WORKSPACE.config.blood) contain a colon and therefore do not select ordinary Bun file paths by name. To require files under nested directories, set `path_globs: .Some(["**/auth*.ts", "**/*security*.test.ts"])` in the trusted Blood configuration. These extra rules use whole-segment glob matching. Leaving them unset preserves the pinned OpenCode decisions.

The [scanner](../packages/ci/src/graph_lexer.blood) reads JavaScript and TypeScript without evaluating source. It decodes escapes in literal module paths, skips comments, distinguishes common type-only imports, and follows calls inside template expressions. The [fixtures](../packages/ci/src/graph_lexer_tests.blood) exercise regexes, Unicode line boundaries, incomplete edits and cache reuse. Scanner changes invalidate older syntax indexes automatically. Computed paths, shadowed loader names and complex type contexts can still produce missing or extra edges. Run an audit before relying on a skip.

The [resolver tests](../packages/ci/src/graph_resolve_tests.blood) cover BOM-prefixed JSONC, CR-only comments, alias precedence, Unicode and multiline Bun preload arrays. A deliberate exception to the TypeScript comparison concerns TOML comments. A quoted path or `]` inside a comment has no effect on Bun. The selector follows Bun here, so inactive paths cannot create edges and an early comment cannot hide later active preloads.

**Literal file reads affect scores.** For `Bun.file("flag.json")` or `fs.readFileSync("./flag.json")`, the [graph](../packages/ci/src/graph.blood) looks up the file from the nearest package directory, falling back to the workspace root. A URL based on `import.meta.url` or a path joined to `__dirname` follows the source module instead. This matches [Smithers BunGraph](https://github.com/smithersai/smithers/blob/766c75b6bad0ace505a472ca32d95787de6c62c8/packages/ci/src/predictive/BunGraph.ts#L189-L201). The graph tracks changed or removed fixtures by path even when the source snapshot omits their content. A bare module import still uses the module resolver. The [CLI regression](../test/opencode_e2e.py) checks a binary fixture in two packages sharing identical test source. A direct read contributes distance 1 and a transitive read through one helper contributes 2. An extreme cutoff can still skip these tests. Use `--run --audit` to check for missed failures.

**Deleted modules force a run.** The Git selector keeps confirmed, absent JavaScript and TypeScript modules as terminal graph nodes. It follows current imports and also probes for deleted modules that could have shadowed a fallback. It never parses the deleted content or schedules a deleted test. A surviving importer runs even at `--threshold 1`. An untracked, regular replacement resolves as a live source. Callers supplying partial snapshots to `ci.graph.discover_cached` must supply confirmed paths in the optional `deleted` set to opt in.

This intentionally differs from [Smithers BunGraph at 766c75b6](https://github.com/smithersai/smithers/blob/766c75b6bad0ace505a472ca32d95787de6c62c8/packages/ci/src/predictive/BunGraph.ts#L356-L367), which drops unresolved static import edges. With a direct import, a two-hop re-export and an unrelated missing import, the upstream graph gave distances `[1, 2, -1]` before deletion, `[-1, -1, -1]` after it, then `[1, 2, -1]` after restoration. [The CLI regression](../test/opencode_e2e.py) checks that Blood retains `[1, 2, -1]` during deletion and requires just the first two tests at the maximum threshold. Their decisions carry `reason: "mandatory"` and `deletedInput` with the changed path. The distance remains the shortest path to any change. Existing reports without this optional field retain their recorded decisions. An offline reader checks consistency but cannot verify an external checkout.

The [script parser](../packages/ci/src/scripts.blood) follows the reference grammar. For example, `bun test src --timeout 5000` limits eligible tests to `src/` and sends only the selected files to Bun. The space before the command and the one before a separate numeric argument must be literal single spaces. Leading and trailing whitespace invalidate a script. The [scope tests](../packages/ci/src/scripts_tests.blood) distinguish ECMAScript whitespace from other Unicode characters. Both predictive switches use the same trim rules.

The [feature tests](../packages/ci/src/scoring_parity_tests.blood) check all 51 inputs on a cold path and exercise missing history, Unicode token boundaries, root-level changes and malformed models. A calibrated slope of zero yields a constant probability determined by the intercept. The CLI still requires the pinned model digest.

## Review a Bun selection

Redirect stdout from the selector into a file outside the checkout. Keep stderr as the Bun log. A failing selection or audit still writes the JSON needed to inspect it.

```sh
smithers-ci opencode --base HEAD^1 > ../plan.json
smithers-ci opencode render < ../plan.json > ../selection.html
```

Open `selection.html` offline. The chart shows up to six files around the selection boundary. It shows up to five selected files and the highest-scoring omissions when both are available. Open a bar to compare its exact score and cutoff. Edited and required files stay in the plan regardless of score. **Try cutoff** advances by distinct scores, keeping ties together, without dispatching work or changing the report. This control is available when a different cutoff can change the selection.

Use **Selected**, **All** or **Omitted** to filter the table. The exported JSON includes every matching file across pages. The HTML itself includes all paths, both sides of the selection and any batch outcomes. Review it before sharing. Run the copied [Code Mode query](../packages/codemode/README.md) against the original JSON. Omitted-file queries require explicit `--include-excluded`.

A batch exit code describes a single Bun process. Use its log for individual test outcomes. An audit failure after passing selected batches is a **false green**. The viewer opens that report on the omitted files. Empty and preview runs never claim a batch passed. A dirty checkout includes local edits and cannot be reconstructed solely from commit IDs.

The renderer accepts a native OpenCode Bun report up to 16 MiB. It validates file membership in every recorded phase, checks selection rules against the compiled policy, and rejects contradictory outcomes and duplicate fields in displayed objects. Unknown fields and process diagnostics are excluded. It cannot verify that the input is authentic. `--pr N` and `--title TEXT` affect the heading only. A malformed report exits 2 without writing a page.

To repeat the [browser check](../test/opencode_browser.mjs) with Node and an existing Playwright Chromium installation, render the two recorded merges. Supply a successful, unaudited run with the original cutoff for [#77775](https://github.com/anomalyco/opencode/pull/77775) and a successful native first-parent comparison for [#77922](https://github.com/anomalyco/opencode/pull/77922).

```sh
smithers-ci opencode render --pr 77775 < run-77775.json > files.html
smithers-ci opencode blood render --pr 77922 < run-77922.json > tests.html
node test/opencode_browser.mjs files.html tests.html
```

## Compare a merge with its parent

With two trusted, clean Git roots and matching installs, [preview the complete schedule](../packages/ci/report/PAIR.md#run-directly-on-two-checkouts). Then run the paired audit from the merge. Write outside the worktrees.

```sh
smithers-ci opencode compare plan --parent ../parent > ../schedule.json
smithers-ci opencode compare run --parent ../parent > ../paired.json
smithers-ci opencode compare render --pr 77775 < ../paired.json > ../comparison.html
```

Only the explicit `run` form executes Bun. Use an isolated host. The runner checks out no refs, tests one batch at a time and never starts tests from a JSON command. A failed merge returns 1 with a valid receipt. Handle the exit status before rendering if your shell stops on failure.

For large packages, add `--batch-files 64` to both planning and execution to limit the number of files per Bun process. Splitting a batch changes the process boundaries. Always compare the two revisions under the same schedule.

Bun comparison totals keep skipped tests, todos and filtered cases separate. A missing package is identified without storing its checkout path. The importer refuses unrecognized counts and incomplete summaries.

For an existing pair of recorded logs, use the [comparison guide](../packages/ci/report/PAIR.md) to run the same batch list on both revisions and import the two Bun logs per batch. A passing selection can hide a failed audit. A failure shared with the parent still blocks the merge comparison. The report keeps duplicate failure titles by digest and counts load diagnostics separately.

```sh
smithers-ci opencode compare capture < private-input.json > paired.json
smithers-ci opencode compare < paired.json > comparison.json
smithers-ci opencode compare render --pr 77775 < paired.json > comparison.html
```

The comparison commands write a report and exit 1 on a failed merge batch, or 3 for incomplete evidence. The offline page lets you compare process outcomes, search file arguments and export the exact JSON. Its counts describe the recorded inputs. Use coverage to check which files were omitted.

## Audit coverage across runs

One selection can have several audits. Keep each command's stdout in its own file **outside the checkout**. The example replays the recorded scoring time on [#77775](https://github.com/anomalyco/opencode/pull/77775). Use a trusted, clean checkout with the dependencies installed. Each `--run` executes repository tests.

```sh
smithers-ci opencode --base HEAD^1 --at-ms 1798784243054 --run > ../selected.json 2> ../selected.log
smithers-ci opencode --base HEAD^1 --at-ms 1798784243054 --targets packages/schema --run --audit > ../schema.json 2> ../schema.log
cat ../selected.json ../schema.json > ../reports.jsonl
smithers-ci opencode coverage < ../reports.jsonl > ../coverage.json
smithers-ci opencode coverage render --pr 77775 < ../reports.jsonl > ../audit.html
```

The first run defines the scope. An initial run restricted to one package can only measure that package. Each additional line must contain a complete `--run --audit` result for one or more packages in the first run. Omit `--targets` to audit the full plan. The reader checks the commit, base, changed paths, classifier, cutoff, scoring time, kill switch, file decisions and batch membership. It rejects dirty checkouts, previews and partial packages. Supply one compact JSON object per line, up to 128 reports, 16 MiB per report and 32 MiB overall.

Both commands use the same exit codes. A partial example like the one above exits **3**. In a script using `set -e`, handle the exit code before continuing. Preserve a failed run's JSON and stderr before rerunning.

| Exit | Meaning | Output |
| --- | --- | --- |
| 0 | Every file in scope was dispatched and every recorded batch passed | Report |
| 1 | At least one selected or audited batch failed, even if a later rerun passed | Report |
| 2 | Invalid input, options or I/O error | Diagnostic on stderr |
| 3 | All observed batches passed and some omissions still need an audit | Report |

**Review packages** opens the packages with failed batches first. Filter the explorer by phase, outcome or path. Open a file for every recorded attempt and a command to repeat its package audit. **Export view** includes every matching file across pages. A file counts once even after several runs. A file in a failed batch may have passed or never started. Use the Bun logs for individual assertions.

The file dialog includes a [Code Mode history query](../packages/codemode/README.md#inspect-batch-history). Use the coverage JSON with the matching provider. Pass `--include-excluded` to make omitted paths visible to the provider.

In `smithers.opencode.coverage.v1`, `falseGreen` is true when selected batches passed and an audit failed. It is false after a fully passing audit and null when the selection failed or passing results are incomplete. Compare failures with a first-parent replay before attributing them to a change. The report measures the supplied plan, cannot authenticate an input, and always leaves `safeHead` null.

For a browser regression, append the local #77775 audit page to the two reference files from the [selection example](#review-a-bun-selection).

```sh
node test/opencode_browser.mjs files.html tests.html ../audit.html
```

## Check the pure ai package

Run from an OpenCode Git root with Blood 0.0.30 on PATH. Choose a trusted checkout. Native tests execute code. This command creates a private working directory and limits the compiler environment. It supplies no OS sandbox.

```sh
smithers-ci opencode blood --base HEAD^1 > preview.json
smithers-ci opencode blood --base HEAD^1 --run > native.json
```

For a shallow checkout, omit `--base` to treat the complete package as changed. `--at-ms N` fixes the scoring time. The profile reads the OIDs for HEAD and the base once and compares the two committed trees by name and object ID. A rename includes both paths. Local edits, other packages, bootstrap scripts and optional adapters stay outside this workspace.

[AI.config.blood](../packages/ci/src/AI.config.blood) pins a one-package workspace and recognizes the source manifest at [OpenCode 2ecef5d1](https://github.com/anomalyco/opencode/tree/2ecef5d18eee1d76602b6d5452fb870bbe7b99cc/packages/ai-blood) and its minimal equivalent. A changed manifest needs a policy review. The gate accepts at most 1,024 plain source files under `src`, each at most 2 MiB, and 32 MiB total including the manifest. It rejects symbolic links, nested manifests and unsupported path names. The full AI workspace at that revision pinned Blood 0.0.26. This profile exercises the zero-dependency library on the Smithers toolchain.

| Output | Interpretation |
| --- | --- |
| `evidence.change` | Commit, scoring time, package-relative paths and compiler reachability. A missing path to a test is recorded as distance −1. |
| `decisions` | Ranking by the structural prior. Every test retains the `run` decision, including tests outside the changed code's call graph. |
| `opencode.native` | Null for a preview. A complete run lists the executed, passed and failed counts and the qualified names of any failures. |
| `opencode.packageLockSha256` | SHA-256 of the committed lock for the HTTP profile. Omitted on the zero-dependency profile. |
| `opencode.providerCatalog` | Optional identity of the separately staged test catalog. Missing means unrecorded. |
| `opencode.safeHead` | Always null. Successful package tests cannot satisfy the repository's other checks. |

A preview or complete pass exits **0**. An observed test failure exits **1** and keeps the JSON report. Invalid input, a compiler refusal or mismatched evidence exits **2** without a partial plan. The [validator](../packages/blood/src/suite.blood) matches every uncached result to the listed test ID, source path, name, snapshot, target and compiler. It rejects skipped tests, duplicates, incomplete observations, timeouts and contradictory totals.

At `2ecef5d1`, the profile checked 62 source files and all 465 tests passed under the native guard. A separate [compiler experiment](../packages/blood/README.md) treated `src/agent_loop.blood` as changed. Six tests were reachable at depth one. All 459 others remained eligible. Seven independent VM traces left the 465 scores unchanged.

To exercise the CLI with a small local fixture, run `python3 -B test/opencode_ai_e2e.py dist/smithers-ci` from this repository. The test commits a regression, checks that the failing test is named, and verifies checkout preservation, policy refusal and cleanup.

### Check the http.Client library

OpenCode [#78032](https://github.com/anomalyco/opencode/pull/78032) moved the library to Blood 0.0.30 with a first-party HTTP client. [#78038](https://github.com/anomalyco/opencode/pull/78038) uses the same package manifest and lock. [#78044](https://github.com/anomalyco/opencode/pull/78044) introduces the public `ai.codec` interface. Its package manifest changes only the first documentation line from “AI SDK” to “AI package”. The profile pins both manifest digests and the same dependency lock. All three revisions require an explicit cache. The original zero-dependency profile still works without one.

Use a trusted checkout and the matching Blood toolchain. The following preparation step downloads the five locked first-party dependencies. Use a separate cache outside the checkout. The preview and run then use `--frozen`, `BLOOD_OFFLINE=1` and the specified cache. The adapter ignores any inherited package cache and never invokes a package fetch.

```sh
set -eu
cache="$(mktemp -d)"
(cd packages/ai-blood && BLOOD_PKG_CACHE="$cache" blood pkg fetch)
smithers-ci opencode blood --http-cache "$cache" --base HEAD^1 > ../preview.json
smithers-ci opencode blood --http-cache "$cache" --base HEAD^1 --run > ../native.json
smithers-ci opencode blood render --pr 78038 < ../native.json > ../tests.html
```

Use `--pr 78038` only when labeling that revision. Keep the prepared cache for later runs or delete it when finished. The compiler reads the reviewed grants from [AI.config.blood](../packages/ci/src/AI.config.blood). It receives the committed library source, the exact package manifest and the lock for `http`, `html`, `schedule`, `tls` and `tls.io`. The command rejects even a whitespace change to either metadata file. It ignores repository workspace directives, bench and replay packages and installer scripts. The HTTP library declares capabilities including networking and processes. Offline dependency resolution does not sandbox native tests. Use a separate OS sandbox for untrusted sources.

The JSON includes `opencode.packageLockSha256`. A lock change forces conservative selection and appears in the changed paths. The source count excludes both metadata files. A run on [486ea721](https://github.com/anomalyco/opencode/commit/486ea721375b81f136a256a185ee8fe2016a62ed) covered 67 source files and executed all 483 tests. Of these, 23 were in edited files, 31 were reachable by one or two edges, and 429 were retained. This is a library test, independent of the upstream benchmark, replay and recording checks.

The [codec revision](https://github.com/anomalyco/opencode/tree/46f7fb1a706ba86e903ca3c10aed586a84cacb59/packages/ai-blood) adds a native test for the 33 JSON files in the [shared provider catalog](https://github.com/anomalyco/opencode/tree/46f7fb1a706ba86e903ca3c10aed586a84cacb59/packages/ai/src/providers/catalog). For this manifest the profile reads the committed catalog from the same HEAD, verifies its Git tree ID, file count, byte length and SHA-256 content digest, then stages the files in its private directory. It supplies `BLOOD_AI_CATALOG_DIR` and `BLOOD_AI_CATALOG_COUNT` to the test. A missing or different catalog stops planning. The JSON source count and changed paths still refer to the Blood library. The catalog is a fixed test input. The older profiles run without it. At this revision the library contained 69 source files. With the shared catalogs, all 511 native tests passed. The initial run without the catalogs failed the shared provider catalog test.

New catalog previews and runs record `opencode.providerCatalog` only after the host checks and stages the input. The object contains the repository-relative `root`, Git `tree` ID, `files` count, total `bytes` and `sha256`. For each file in Git order, append the filename, a NUL byte, the lowercase SHA-256 hex digest of the file and another NUL byte. The catalog digest is SHA-256 over that sequence. This identifies staged inputs, without claiming every file was read by a test.

Older records can have the same HEAD and lock with different test inputs. Leave the original JSON unchanged. When no catalog identity was recorded, the HTTP report shows **Not recorded**. Make a fresh run to capture one.

Run the [installed CLI test](../test/opencode_http_e2e.py) from the Bloody Smithers root. The temporary repository checks a lock-only change, an offline preview, a full guarded run, both renders and refusal of unreviewed edits. With the #78044 checkout, pass the shared catalog to also verify the codec profile, including an ignored local edit and refusal of a changed committed file.

```sh
python3 -B test/opencode_http_e2e.py dist/smithers-ci "$OPENCODE/packages/ai-blood" "$cache" \
  --catalog "$OPENCODE/packages/ai/src/providers/catalog"
```

### Reproduce the change against the parent

In [OpenCode #77922](https://github.com/anomalyco/opencode/pull/77922), a body override could silently drop an image URL. The [request comparison](../examples/opencode/parity/README.md) sends 31 synthetic requests through the parent and merged Blood encoders and scores both against the unchanged TypeScript implementation. The parent matched 22 cases. The merge matched all 31. No API requests are sent.

Keep this check separate from both the pure library run and [OpenCode’s cassette suite](https://github.com/anomalyco/opencode/blob/773da6773e0afe1ce06f5c46f338efd1a74a910d/packages/ai-blood/AGENTS.md). At this revision, the upstream TypeScript comparison matched 414 of 414 evaluated interactions out of 543 indexed rows. It lists one audited skip and 128 remaining rows. Those include all 40 video interactions. The upstream noncore check exercised these 40 in Blood. It checks replay outcomes and counts, so it cannot establish equality of submission bodies. The independent 31 cases check that specific boundary.

### Explore the tests offline

Save the JSON even when a test fails. This example preserves the original exit code and renders only complete results.

```sh
status=0
smithers-ci opencode blood --base HEAD^1 --run > native.json || status=$?
if [ "$status" -le 1 ]; then
  smithers-ci opencode blood render < native.json > report.html || exit 2
fi
exit "$status"
```

Open `report.html` locally. Each square represents one test in ranking order. For suites over 1,200 tests the chart shows proportions. Click a legend entry to filter by impact, press `/` to search by name or source path, and open a test to see its exact ID, graph distance, ranking score and a [Code Mode query](../packages/codemode/README.md#inspect-an-opencode-blood-run). A preview shows unrun tests and leaves execution counts blank. A red run links directly to the failures.

Open **Run details** or **Plan details** for the package scope and recorded input digests. Choose **Close** or press Escape to return focus to the button that opened the dialog. A **Conservative** test is mandatory even without a known graph path. A change to the package manifest or lock can cause this, as can an incomplete import graph. **Retained** tests have no known path and still run under the whole-package policy.

**Export view** writes all matching tests across pages as a JSON extract, including any recorded lock and catalog identities. Keep the original result for Code Mode and future renders. The offline page embeds every test name, the input paths, and commit IDs, including rows hidden by filters. Review that information before sharing.

To check more profiles, pass `--profiles` followed by rendered pages to the [browser check](../test/opencode_browser.mjs). Each `.html` file needs the original `.json` beside it with the same stem. For example, add `--save-profiles profiles` to the installed CLI test above to write synthetic HTTP and catalog fixtures into a new directory. After rendering `files.html` and `tests.html` as above, run the following command.

```sh
node test/opencode_browser.mjs files.html tests.html --profiles profiles/*.html
```

The renderer reads up to 16 MiB from standard input and needs no checkout, provider, compiler or network. It checks the same fields as Code Mode, drops raw diagnostics and trace data, and exits 2 on a malformed plan. It cannot authenticate a report. Optional `--pr N` and `--title TEXT` set display labels only.

At [OpenCode #77922](https://github.com/anomalyco/opencode/pull/77922), comparing `773da677` to its first parent `36d27782` gave 20 tests in the edited file, one related provider test at distance one, and 444 retained tests. The native guard ran all 465 and each passed. The profile included two changed Blood inputs. The documentation change was outside its scope.

## Search a saved run

To find a file or test in a large report, pipe the original JSON to the installed CLI. The [compiled Blood flow](../packages/ci/search/src/opencode/search/flow.blood) runs without a checkout, toolchain, model or provider. This operation reads a report and performs no test execution.

```sh
smithers-ci opencode search plugin < plan.json
smithers-ci opencode search --ignore-case --limit 10 video < native.json
smithers-ci opencode search --ignore-case --limit 10 --offset 10 video < native.json
```

On OpenCode #77922 the last two commands return the first 20 of 22 matching test names. Read `nextOffset` for the next page. Stop when it is `null`. The offset counts **matches**, starting at zero. The default page size is 50, with a maximum of 100. An empty page is successful. Invalid input exits 2.

- A file plan returns selected paths only. Their status is `selected` even after a successful run, since an aggregate Bun result cannot establish each file’s outcome.
- A Blood report returns ranked test targets with `unrun`, `passed` or `failed`. Each hit keeps the original distance, score and reason.
- Search treats 1–128 UTF-8 bytes literally, rejecting ASCII control characters. Use `--` before a leading hyphen. The optional `--ignore-case` accepts printable ASCII terms and uses the same case folding as [Smithers grep](../packages/std/README.md), including the Kelvin sign and long s.

Applications with `caps: []` can depend on `ci.search` and call `ci.search.run(text, query)`. For an already validated Code Mode projection use `ci.search.find(report, query)`. Both paths leave excluded paths out of the results. The [external consumer](../packages/ci/search/test/consumer.py) checks the source digest and invokes that same implementation as `opencode/search` through the [file router](../packages/fs/README.md).

## Independent cache experiment

The [deterministic utility build](../packages/build-cli) runs one isolated Bun process per uncached pair. The four original source snapshots produced these receipts. A failed execution never populated the cache.

| Snapshot | Executed | Reused | Full Bun cross-check |
| --- | ---: | ---: | --- |
| Initial | 8 | 0 | 61 passed |
| One changed pair | 1 | 7 | 63 passed |
| Deliberate regression | 1 | 7 | 61 passed, 2 failed |
| Restored | 0 | 8 | 63 passed |

The [Code Mode adapter](../packages/codemode) lets callers inspect CI selection reports through Anomaly’s provider or an injected Blood service. By default the host sends the summary and selected rows. Use `tools.ci.explain({file})` with an exact repository-relative path to inspect the score, reason and decision. Both an excluded path and an unknown path return `null`. To reveal excluded paths for one query, opt in at the CLI.

```sh
smithers-ci codemode --report plan.json --include-excluded --code '
  const [row] = await tools.ci.excluded({limit: 1})
  return row ? await tools.ci.explain({file: row.file}) : null
'
```

The answer describes the saved plan. It cannot rescore a file, run tests or issue a factory proof.

## Read a decision

On a clean checkout, the selector binds the current tree, ordered parents, model generation, changed paths, timestamp, eligible files, distances, scores and rules to one local decision. Read `factory.heads.unsafeHead` for the scored commit. Its pending full verification is unfulfilled. `safeHead` stays null, including after a successful subset or audit run. On a dirty checkout the selector still analyzes the working copy and reports `factory.status` as `dirty` without any commit heads.

To repeat a plan, pass `--at-ms` with its `scoredAtMs` value, keeping the same checkout, binary, model, base, targets and options. Cache hits and measured times may differ. Compare `factory.heads.chain` and the ordered decisions. Each CLI invocation starts a local preview. The [pure library](../packages/ci/chain) can instead consume a sequence of commits, retain a busy verification snapshot and reduce authenticated evidence. This CLI never writes a Git ref or reports an authenticated build.

## Reproduce the five files

Follow the [build instructions](../README.md#try-the-opencode-selector) and keep the selector outside the test repository. A trusted maintainer can replay the merge in a disposable environment with no production credentials.

```sh
git clone --filter=blob:none --no-checkout https://github.com/anomalyco/opencode.git oc-replay
cd oc-replay
git fetch --depth=2 origin 025b02e3367c01a4de32f6bcf8242af75e1123e2
git checkout --detach FETCH_HEAD
git rev-parse HEAD^1
bun install --frozen-lockfile --ignore-scripts --filter '@opencode/core'
"$BLOODY_CI" opencode --base HEAD^1 --at-ms 1798784243054 --run > ../opencode-report.json 2> ../opencode-report.log
```

The first parent is `89dabb2182e3c1d0c6db460d43a7e27b9a978121`. The local comparison used the merge's tracked sources, package manifests, Bun and TypeScript configs, and the core workspace dependencies. Compare the actual list before assuming the selection remains identical over time.

| Selected path under packages/core/test | Import distance | Reason |
| --- | ---: | --- |
| plugin/provider-azure.test.ts | 2 | flagged |
| plugin/warming.test.ts | 0 | edited |
| session-project-fallback.test.ts | 4 | flagged |
| tool-shell.test.ts | 3 | flagged |
| tool-subagent.test.ts | 3 | flagged |

## Check the reference and build the offline report

Run this command in the Bloody Smithers checkout. Use the JSON and matching stderr log from the same clean run above. The generator checks all 1,320 ordered file, project, distance, reason and run tuples against the original portable TypeScript selector, as well as the classifier, cutoff, executed paths and Bun counts. It accepts only this reference PR. It embeds the report and test log in one offline HTML file, so review the log before sharing it.

```sh
python3 examples/opencode/generate.py /path/to/opencode-report.json dist/OpenCode-77775.html
```

The cutoff simulator also needs scores for the 1,315 skipped files. The generator compares the exact three changed paths, the scoring time and every score, including those below the cutoff, with the pinned native run. Scores are rounded to 12 decimal places for the digest. A separate check ensures the 1,270 distinct scores retain their tie groups. Duplicate JSON fields are refused. Timing and syntax cache hits can vary.

Run the [replay tests](../examples/opencode/test/test_generate.py) against that same file to verify these checks. Without a report the command runs the fixture-independent cases only.

```sh
SMITHERS_OPENCODE_REPORT=/path/to/opencode-report.json python3 -B -m unittest discover -s examples/opencode/test
```

### Recompute the saved scores independently

The [offline comparison](../test/opencode_saved_contract.py) checks both OpenCode recordings against pinned Smithers functions and a [Blood consumer](../test/opencode_saved_contract.blood.in). Use the two selected runs in the review kit. The first report contains one selected batch. Supply the native test result for the second report. Keep the full audit separate.

```sh
BLOOD_JOBS=1 python3 -B test/opencode_saved_contract.py "$BLOODY_CI" "$RUNTIME" "$SMITHERS" \
  "$REPORTS/Run-77775.json" "$REPORTS/Run-77922.json"
```

Here `RUNTIME` is the installed `codemode` directory. The local Smithers object store must have [6f2a69c](https://github.com/smithersai/smithers/tree/6f2a69ca1f9d6b22fee783c7ac08813bc5257c51) for the original Bun selector and [1737ced2](https://github.com/smithersai/smithers/tree/1737ced2cff41827520e37a5a20c4cef7bb518ce) for the later Blood test rule. The script checks the source digests before loading any reference function. It uses recorded names, ownership, paths and graph distances. It does not rediscover the graph or rerun OpenCode.

The check recomputes 1,320 model scores, 1,320 disabled-model scores and 465 native test scores. It allows an absolute difference of 10⁻¹² while requiring identical decisions, order, execution grouping and Code Mode projections. Four negative cases change a score, duplicate a file, swap ranked tests or change a graph distance. The selected-run coverage command must report 1,315 unverified files and exit 3. This check cannot certify a merge.

## Configure and recover

Edit the trusted Blood sources linked above and rebuild the binary. The `.config.blood` suffix distinguishes these files from Blood's own package and workspace manifests on case-insensitive disks. A checkout's package scripts supply the test flags. Explicit `--targets` takes the directories left after Turbo filtering. Omit the step when Turbo has no remaining packages.

The historical default cutoff is 0.009109759700355323. In the original replay it missed five of nine failing file observations. Use `--threshold 0.0052743961074482185` for a less aggressive plan or `SMITHERS_PREDICTIVE_CI=off` for every eligible file. Neither mode covers unsupported packages or non-Bun checks. A selected run with no matching files launches no Bun process. A requested package with no supported script or no tests is an error.

Place the matching model next to the executable, or pass `--model PATH` for another copy of the same verified bytes. Keep both together when upgrading. The derived syntax index at `$(git rev-parse --absolute-git-dir)/smithers-ci/predictive/bun-imports-blood-v1.json` can be removed to force a cold parse. The version 4 index stores module names and literal file references. It rebuilds older entries on first use. Keep the optional in-memory cache for `ci.graph.discover_cached` private to one scanner version. Never restore that cache from a different trust boundary. If the previous selector stored a custom policy in that directory, migrate its mandatory patterns and disable switch into the trusted Blood workspace and archive the old policy before running.

## Explore the recorded decisions locally

A standalone HTML report can combine the selector's JSON and Bun log with an optional local factory inspection. In the review bundle these inputs are named `opencode-report.json`, `opencode-report.log` and `opencode-factory.json`. The generator is specific to the reference merge. It checks the pinned decision digest, result and commit identities before embedding data.

```sh
python3 examples/opencode/generate.py opencode-report.json run.html --factory opencode-factory.json
python3 test/opencode_report.py opencode-report.json --factory opencode-factory.json
bun --no-install --no-env-file test/opencode_report.mjs opencode-report.json
```

Open `run.html` locally. Choose **Simulate cutoff** and use the slider or **More** and **Fewer** controls. Files at exactly the threshold run. Files with identical scores move together. Edited and mandatory tests stay selected. Open **Changes** to inspect additions and removals. **Reset** restores the original view. Simulation never rewrites the exported run or invokes the test runner.

A [standalone Blood inspection](../examples/opencode/inspection) exports the committed workflow inventory, including the reason for each exclusion. It reads Git objects and omits command bodies.

Open **Factory** to see required checks, grouped by outcome. Filter by a particular blocker, such as a toolchain, and search by job, setup input, workflow path or check ID. Several reasons can apply to the same check. A selected-file pass cannot satisfy the factory.

The report supports five inspections of the same merge. The inspection name appears at the top of **Factory**. Matrix expansion can turn one workflow job into many distinct checks.

| Inspection | Required | Blocked | Pending | Witnessed exclusions |
| --- | ---: | ---: | ---: | ---: |
| Original inspection | 280 | 1 | 279 | Unrecorded |
| Workflow conditions | 177 | 144 | 33 | 61 |
| Setup and dependencies | 177 | 144 | 33 | 61 |
| Literal matrices | 348 | 315 | 33 | 99 |
| Workflow preparation | 346 | 313 | 33 | 99 |

Setup and dependencies changed 66 check identities. The literal matrix inspection expands cells with typed include and exclude rules. The workflow preparation inspection treats two artifact downloads as setup, preserves the steps that use their outputs and clears stale blockers from 45 witnessed exclusions. A local checkout cannot execute a runnable job that needs a downloaded artifact without evidence that its inputs are present. The generator checks every page against the reference for that inspection. It rejects mixed snapshots, duplicate fields and attempted or verified checks.

### Inspect the exclusions

Use a matching `--inventory` to include witnessed exclusions. Workflow preparation has 445 entries with 85 unknown conditions. The literal matrix inventory has 447 entries with 86 unknown conditions. Six workflow jobs have multiple distinct matrix cells. Their summaries show the runner and a short matrix digest. Search by digest to isolate a cell and expand a row to read the full identifier. The **Excluded** tab explains each by its workflow event or condition and shows the witness digest. A condition that cannot be resolved stays required. Filtering and changing the prediction cutoff leave this recorded inspection untouched.

```sh
python3 examples/opencode/generate.py opencode-report.json run.html \
  --factory opencode-factory.json --inventory opencode-inventory.json
python3 test/opencode_report.py opencode-report.json \
  --factory opencode-factory.json --inventory opencode-inventory.json
```

With Playwright and Chromium available locally, run `node examples/opencode/test/factory_browser.mjs run.html`. This checks the rendered inspection at desktop and phone sizes, including keyboard access, blocker filters and the exclusion evidence.

The factory input is one JSON object containing `status`, `revision` and `checks`. Attach the pinned merge with a fresh local state directory and `--history 1`. Save `status --json` and the first `inspect --json` response as the first two fields. For the last field concatenate the check items from every page in order, following `inspect --after CURSOR --json` until `checks.next` is null. Keep the line unchanged between pages. Workflow preparation records 75 distinct blockers for 313 blocked checks. Literal matrices recorded 77 for 315. Setup and dependencies recorded 61 for 144. Expand a blocked row to see its recorded remedy, or search for the required tool or runner. Older captures with revision-only blockers retain their original guidance. The viewer validates the stored messages, remedies and phase together with the check pages. Use the [inspection example](../examples/opencode/inspection) with `darwin-arm64` for the optional matching inventory.

For a disposable local CLI demonstration, set `BLOODY_CI` to the absolute path of the executable and run `examples/opencode/demo.sh`. It creates a temporary Git repository, inspects the first commit, advances the line, replays events and removes its own fixture. The tour requires exit 3 and an explicit no-execution message from `check --unsafe`. A successful inspection cannot pass a test gate. The packaged tour can also query the saved report with Anomaly Code Mode when Bun is available.

The [tour test](../test/opencode_demo.py) runs the packaged script from a path with spaces and checks cleanup after success and failure. Run `python3 test/opencode_demo.py dist/smithers-ci`. It checks both recorded commit IDs, consecutive events, the absence of a verified head and preservation of the caller's directory. The [report generator tests](../test/opencode_report.py) cover mismatched run records, and the [cutoff tests](../test/opencode_report.mjs) cover ties and exact boundaries.

### Repeat runs

Pass `--replays attempts.json` to show later attempts separately from the recorded metrics. Use the full merge OID in `commit` and an ordered `runs` array. The first row must match the recorded Bun log. Give each row a distinct `label`, a `state` of `passed`, `failed`, `interrupted` or `running`, and counts for `passed`, `skipped`, `failed` and ShellTool `timeouts`. Use null for unavailable counts. An optional `context` string explains the observation. These supplied observations never change the exported plan or the verification state.
