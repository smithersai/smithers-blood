<p align="center"><img src="docs/bloody-smithers.svg" width="750" alt="Bloody Smithers"></p>

**Run the Bun tests most likely to matter for an OpenCode change.** Inspect every file decision, run the selection, then audit the omissions independently. The selector and workflow engine compile to native code with [Blood](https://github.com/anomalyco/blood).

On [OpenCode #77775](https://github.com/anomalyco/opencode/pull/77775), the Blood selector agreed with the original Smithers plan on all 1,320 files. Bun ran five files, including four unedited tests. **210 passed, 7 skipped, 0 failed.** The [audit of the other 1,315 files](docs/opencode.md#audit-coverage-across-runs) returned six failed package batches on an isolated Mac. Replaying the 437 omitted core files on its first parent reproduced all 20 failing test names. Keep the project's required full checks.

For Blood projects, [rank tests with compiler and VM evidence](packages/blood/README.md). The plugin uses the native classifier and can send the same evidence to TypeScript Smithers CI.

## Try the OpenCode selector

Literal file reads such as `Bun.file("flag.json")` now contribute to dependency distance even when the fixture has been deleted. This can change the score without making a test mandatory. The first run rebuilds older syntax caches once.

When a tracked JavaScript or TypeScript module disappears, the selector follows its surviving importers and requires their tests, even at threshold 1. Inspect `deletedInput` on the decision to trace the missing source. The [OpenCode guide](docs/opencode.md) explains this deliberate difference from upstream.

Use macOS arm64 or Linux x86-64 with [Blood 0.0.30](https://github.com/anomalyco/blood/releases/tag/v0.0.30), Clang, Git, Python 3 and Bun 1.4.5. Install the SQLite development library for the durable runtime. From this checkout, build and run the self-contained regression fixture.

```sh
blood pkg fetch
mkdir -p dist
blood build ci.main -o dist/smithers-ci
cp packages/ci/models/opencode-model.json dist/
python3 test/opencode_e2e.py dist/smithers-ci
python3 test/opencode_coverage_e2e.py dist/smithers-ci
export BLOODY_CI="$PWD/dist/smithers-ci"
```

In an OpenCode Git checkout, preview the previous commit's changes. The first three commands preview the plan, render it and search the selection. Only the last runs test code. Use an isolated, trusted checkout with its dependencies installed and no credentials.

```sh
"$BLOODY_CI" opencode --base HEAD^1 > ../plan.json
"$BLOODY_CI" opencode render < ../plan.json > ../selection.html
"$BLOODY_CI" opencode search plugin < ../plan.json
"$BLOODY_CI" opencode --base HEAD^1 --targets packages/core --run
```

Add `--audit` alongside `--run` to also run the omitted files. A failure in either phase exits 1. Bad input or setup exits 2. If the selection passes and the omissions fail, the report records `falseGreen: true`. A prediction never supplies a verified build result.

Open [the offline selection report](docs/opencode.md#review-a-bun-selection) to see which files crossed the cutoff, simulate a different cutoff, or inspect an audit failure.

[OpenCode API and replay](docs/opencode.md) · [Factory calibration](packages/ci/factory) · [Package coverage](PORTING.md) · [Search the API](examples/package-guide) · [Flow API](packages/flows) · [Offline query replay](packages/chain/cli) · [Decision history](packages/ci/chain) · [Proof checks](packages/targets/src/proof_tests.blood)

## Check OpenCode’s Blood package

For OpenCode [#78032 and #78038](docs/opencode.md#check-the-httpclient-library), prepare a Blood package cache and add `--http-cache ABSOLUTE_DIR` when collecting the report. For the earlier zero-dependency `ai` library, run these commands from a trusted OpenCode repository. Add `--run` to execute **every** test in that package with the native guard.

```sh
"$BLOODY_CI" opencode blood --base HEAD^1
"$BLOODY_CI" opencode blood --base HEAD^1 --run > native.json
"$BLOODY_CI" opencode blood render < native.json > report.html
"$BLOODY_CI" opencode search --ignore-case video < native.json
```

[Search saved results](docs/opencode.md#search-a-saved-run) or open [the offline report](docs/opencode.md#explore-the-tests-offline) in a browser to see every test, inspect its relationship to the change, or export filtered results.

The [Blood profile](docs/opencode.md#check-the-pure-ai-package) reads committed files and creates its own workspace. It needs Blood 0.0.30 on PATH. This path is independent of Bun and the trained OpenCode selector.

## Track a local CI line

Run these commands in a trusted Git checkout. The local factory records the committed head, derives required checks from manifests and workflows, and stores its journal outside the checkout.

```sh
"$BLOODY_CI" attach --history 1
"$BLOODY_CI" status
"$BLOODY_CI" inspect HEAD --limit 20
"$BLOODY_CI" sync
```

Use `check --unsafe` to see the speculative decision after sync. An inspection without test execution exits 3. The head stays speculative until an authenticated runner supplies a complete proof. Local verification reports a blocked operation while that runner is unavailable. The standalone selector can run tests separately. See the [local CLI guide](packages/ci/local/CLI.md) for JSON, settings, event replay and read-only MCP.

[Run a real comparison](examples/ci/comparison/README.md) in a private Git repository. The [Blood host](packages/ci/README.md) verifies a matching commit, preserves that safe head across a failed comparison and recovers after an interrupted write. The [typed client](packages/ci/api/CLIENT.md) supports all 20 factory methods and event watches.

## Write a workflow in Blood

The [example application](examples/hello-flow) depends on `flows`. It declares a typed input, binds the name to an action and provides that action through an interpreter layer. It needs no database or subprocess permission.

```sh
blood build hello_flow.main -o dist/hello-flow
dist/hello-flow Ada
```

The interpreter logs the action to stderr and prints `Hello, Ada!` to stdout. An empty name exercises a typed failure. [Declaration, planning and execution](packages/flows/README.md)

For work that spans processes, [run a durable workflow](packages/flows/README.md#durable-execution-with-sqlite) with the optional SQLite adapter. The example saves a draft, waits for approval and resumes from a new process. Its journal records one accepted signal and two action attempts, even when you repeat approval and resume.

## Query a plan in Code Mode

[Anomaly Code Mode](packages/codemode) is the default provider for both CLIs. Install it once alongside the binary. Run from the Bloody Smithers checkout with the selector built above.

```sh
mkdir -p dist/codemode
cp packages/codemode/provider/{provider.mjs,package.json,bun.lock} dist/codemode/
(cd dist/codemode && bun install --frozen-lockfile --ignore-scripts)
python3 packages/codemode/check-provider.py dist/smithers-ci dist/codemode
```

From the OpenCode checkout, inspect the selected paths with a read-only query.

```sh
"$BLOODY_CI" opencode --base HEAD^1 > ../plan.json
"$BLOODY_CI" codemode --report ../plan.json --code 'return (await tools.ci.selected({})).map(x => x.file)'
```

Use `tools.ci.explain({file})` to look up the recorded reason and score for one test. The host keeps skipped files private by default. Pass [`--include-excluded`](docs/opencode.md) to enable `tools.ci.excluded({offset, limit})` and explanations for skipped files. Refresh `provider.mjs` when upgrading an existing installation.

Applications can provide a different [Blood Runtime layer](packages/codemode/src/runtime_tests.blood). Provider failure is explicit. The existing hyphenated `code-mode` command runs the separate Blood and gVisor protocol.

## Replay the deterministic build

The [eight-target OpenCode utility example](packages/build-cli) uses typed Blood workspace and package configuration. It can reuse previously successful executions of the exact declared inputs. A prediction never creates a cache entry.

```sh
blood build build_cli.main -o dist/smithers-build
python3 packages/build-cli/test/cache_e2e.py dist/smithers-build
```

## Durable workflow runtime

The original runtime targeted [Smithers 22e35152](https://github.com/smithersai/smithers/tree/22e35152356d4d1a9f46e8e93a26be620af7a1a6) and Effect 4.1.1. Its command-line examples follow. Existing SQLite databases keep their schema. Back up state before upgrades and keep the previous executable available until the new one passes your replay tests.

The first slice is an offline Control flow catalog. `catalog replay` reads recorded flow pages from standard input, follows opaque cursors, bounds the catalog, preserves input schemas, filters reserved flows, and shows the public fields of discovery warnings. Blood's `Control` service separates the catalog reader from the replay adapter. Standard input, output, and map seeding also use injected services.

## Build and try it

Install Blood 0.0.30, Clang 16 or newer and a current SQLite development library. The supported targets are macOS arm64 and Linux x86-64. [Blood release notes and downloads](https://github.com/anomalyco/blood/releases/tag/v0.0.30)

Durable workflows need SQLite with STRICT tables, `json_valid()` in CHECK constraints under `trusted_schema=OFF`, and `unixepoch('subsec')`. Debian 12’s SQLite 3.40.1 lacks the latter two features. Use a compatible library for both the executable and Python tests. The [host check](test/check_host.py) probes Python’s linked library before the suite runs. Engine migrations also check the native connection for JSON validation and subsecond timestamps before installing the ledger. A missing function or unsupported timestamp modifier returns `migration_sqlite version 20`. If only the CLI fails, inspect the SQLite linkage of the executable with `ldd` on Linux or `otool -L` on macOS.

```sh
mkdir -p dist
blood pkg fetch
blood check
blood lint
blood build smithers.main -o dist/smithers-blood
dist/smithers-blood --help
flow_root="$(mktemp -d)"
printf '# Hello\n' > "$flow_root/hello.md"
dist/smithers-blood ls --flow-root "$flow_root" --json
printf '%s\n' '[{"page":{"_tag":"flows","items":[{"flowId":"hello","description":"Example flow"}]}}]' \
  | dist/smithers-blood catalog replay
```

`catalog replay` takes a JSON array of records. Omit `cursor` on the initial record. Put the prior page's `nextCursor` in the record for its continuation. Input order is independent of cursor order.

Local listing reads path-named Markdown entries through open directory descriptors. It reads bounded metadata, preserves nested flow names and the Markdown input schema, and reports root-level, duplicate-entry, unreadable, and oversized inputs. The scanner skips symlink entries. Module entries preserve discovery precedence and currently produce a diagnostic. The explicit directory replaces project source resolution for now. Featured projections, full metadata diagnostics, and module descriptor extraction remain open.

On a fresh checkout, `blood pkg fetch` downloads the locked YAML dependency before `blood check`. After building, run `python3 test/catalog_e2e.py dist/smithers-blood`. The [replay tests](test/catalog_e2e.py) shuffle recorded pages and compare the command’s output with the expected flow order. A repeated cursor must produce an error on standard error, no standard output and exit status 1.

Update the affected pages in the same change as a [linked test](.smithers/doc-tests.json). [Smithers dependency checks](https://github.com/smithersai/action/blob/201f5da6e2334d60b13ad220f33c391a5403cbab/docs/impact.md)

## Benchmark catalog replay

After building the CLI, run `python3 bench/catalog.py dist/smithers-blood` on Linux or macOS.
The benchmark replays one page and 16 reverse-ordered pages. Each contains
100 public flows and one reserved flow. It checks the entire JSON result,
including cursor order, Unicode descriptions, input schemas and filtering.

Each case warms up once and reports nine wall-clock samples and their median
in nanoseconds. Timing includes process startup, stdin and stdout. Fixture
creation and output verification are outside the timer. The final line gives
the largest child process peak resident size across both cases in bytes.
Compare builds on the same machine with the same compiler and Python version.

## Rehearse a workflow plan

`smithers-blood plan rehearse` reads a compiled plan projection and prints the start and settlement trace. It runs the Blood admission policy and dependency coordinator on a virtual clock. Virtual durations are optional and default to one millisecond per node, aligned with the persisted plan order. The input uses the Smithers `planId`, `flow`, `nodes`, `kind`, `priority`, and `dependsOn` fields. Rehearsal simulates successful settlements and skips digest validation and execution. Completions at the same virtual time settle in plan order, with a fresh admission pass after each settlement.

```sh
printf '%s\n' '{"plan":{"planId":"demo","flow":"demo","nodes":[{"id":"compile","kind":"step","priority":0,"dependsOn":[]},{"id":"verify","kind":"step","priority":0,"dependsOn":["compile"]}]},"concurrency":{"steps":1}}' \
  | dist/smithers-blood plan rehearse
```

`smithers-blood plan admit` accepts the ready candidates, active permit counts, and optional concurrency limits. It follows the pinned Smithers policy for exact priority plus age, plan-order ties, saturation, and the separate agent cap. The graph coordinator verifies dependencies and cycles before admitting any node. At the CLI boundary, malformed numeric fields fail JSON validation with `InvalidInput`.

## Compile, verify, and store a Smithers plan

```sh
smithers-blood plan compile < drafts.json
smithers-blood plan elaborate < elaboration.json
smithers-blood plan verify < plan.json
smithers-blood plan diff < comparison.json
smithers-blood plan workflow [ROOT] < plan.json
smithers-blood plan get ID --state state.sqlite --json
smithers-blood plan record --state state.sqlite --json < record.json
smithers-blood plan append --state state.sqlite --json < appended-plan.json
```

Pass `{"planId":"PLAN","flow":"FLOW","nodes":[...]}` to compile drafts, or `{"plan":{...},"nodes":[...]}` to elaborate an existing plan. Compilation resolves material references in dependency order and derives each key and approval digest. Elaboration preserves the verified prefix and adds one generation.

These commands normalize workspace paths, layer names, and capability names with Unicode 17.0.0. Read and write declarations may use globs or filegroups. Write declarations may also name output trees. They derive each node key from its material and earlier dependencies and check the base and current approval digests. The SQLite reader checks the plan and ordered node records in one statement and returns JSON `null` for a missing plan. It uses the verified `dependsOn` records for dependencies. Plan analysis folds case and separator aliases, applies writer conflict strategies, and infers dependencies from producers. Static overlap uses glob includes conservatively. Structured declarations can consume the bounded work budget sooner than the upstream planner. A failed verification reports a stage such as `node_key` or `approval` without including the plan contents.

`plan record` reads `{"plan":{...},"createdAtMs":0}` and records a verified generation-zero plan. Repeating the same admission returns `ExistingSame` even if the plan has grown. A competing base returns `Conflict` with the current digest. `plan append` reads the full next-generation plan and checks the existing envelope and verified prefix before committing the new nodes, edges, and digest together. Writes require the pinned plan migrations through 4004.

`plan diff` reads `{"previous":{...},"next":{...}}` and verifies both plans for the same flow. It pairs exact identities first, then moved content keys in earlier-plan order, then remaining matches by node ID. The report lists added, removed, rekeyed, and unchanged nodes. A rekeyed node includes the material fields that changed, including inputs whose referenced node acquired a different key.

`plan workflow` verifies a generation-zero plan and projects a connected, effect-free graph into a Blood workflow definition. It supports JSON success and failure values, named joins, sequences, inline calls, and planned inputs. It returns `planId`, `planDigest`, `resultNode`, and `definition`. The result node defaults to `root` and can be named explicitly. Put the returned `definition` in a normal workflow submission, then find `resultNode` in the completed outputs. The importer refuses JavaScript closures, external effect declarations, capability or layer declarations, and ambiguous input markers. A referenced property must exist in the returned JSON data.

An imported action must declare a sealed, versioned contract. The projected step pins the declaration digest and version. Before creating a run, Blood checks that the injected action catalog attests to both and provides a replayable handler without external effects. The example catalog includes `portable-count-lines` with a schema for `{"text":"..."}`. Imported actions use the native attempt and replay path. Sharing the upstream action cache remains open.

## Inspect a 0.x project

Run `smithers-blood migrate --plan < snapshot.json` for a JSON report or add `--markdown` for the review copy. The [snapshot example](packages/smthrs/README.md) illustrates a blocked workflow. Exit zero means the plan was generated. Review its findings before an upgrade. This command never opens the source tree or applies changes.

## Initialize or upgrade an engine database

```sh
smithers-blood database migrate --state state.sqlite --json
```

The command installs the pinned SQLite schema for the journal, run store, step cache, engine, and plan store. It creates a new file with owner-only permissions and returns the migrations applied by the call. An up-to-date database returns `[]`. Existing databases keep their migration names, including the recognized step-cache alias, and their SQLite journal mode. Upgrades can append to an installed package block after a later block has advanced the ledger. Missing earlier migrations, unrecognized names at known IDs, and legacy databases without a ledger are refused. Schema changes, data backfills, and new receipts commit together. The legacy journal backfill inspects up to 100,000 rows per source.

The SQLite definitions in `packages/engine-store/src/engine_schema.blood` come from the pinned Smithers migration sets run through the Effect Bun SQLite driver. From that checkout, regenerate the file with `bun --preload vibelang/bun /path/to/smithers-blood/verify/schema/generate.ts`. The runtime uses Blood and SQLite directly.

Use `database migrate --state state.sqlite --json --time-travel` to include the pinned time-travel schema. The upgrade assigns existing legacy archive entries to generation zero and initializes the current generation where needed. The time-travel SQL definitions use the same generator with its `time-travel` argument.

## Read and record time-travel snapshots

Pass `{"runId":"RUN","frame":{"lineageId":"LINEAGE","seq":20}}` to `smithers-blood time-travel snapshot-at --state state.sqlite --json`. It returns the latest anchor at or before the sequence on that run and lineage, or JSON `null`. The `snapshots` command accepts `{"runId":"RUN"}` and returns the latest anchor from each lineage.

Pass an array of snapshots to `record-snapshots` using the same state flags. Each snapshot adds a `changeId` and may include `operationId` and `planDigest`. A repeated coordinate replaces its anchor metadata. The batch commits together and returns the number of submitted snapshots.

The `descendants` command accepts the same frame query as `snapshot-at`. It returns the attached and detached descendants crossed by that frame. It reads stored fork links, successful child-spawn records, and original handoffs in one SQLite snapshot. The walk follows attached descendants transitively and reports detached edges at the boundary. Native child and race admission record each new child in the parent's journal before committing. These child runs have independent journals and appear as detached for time travel.

Use `attempts-at` with a frame query to list the attempts that had started by that point. It retains untagged legacy events and inherited history for a recorded fork. Use `archived-at` with `{"runId":"RUN","seq":20}` to check whether that offset was archived. Include `"generation":0` to check just the legacy generation.

Use `state-at` with a frame query to reconstruct the latest recorded run state. The response is `{}` before the first state decision and `{"state":null}` when the decision explicitly recorded null. A retained modern fork keeps its own payload, key origins, and recorded parent when it reads inherited history. Its v1 state fields follow the generated schema from the pinned Smithers Effect codec. Native Blood workflows publish state decisions when a run is created or writes its state, including child admissions. A state that would change under journal redaction is recorded as null with a reason on the decision record.

Use `reserve-fork` with a frame query to reserve a child ID. `renew-fork` accepts `{"childRunId":"ID"}` and refreshes an unreclaimed reservation. `abandon-forks` accepts `{"staleBeforeMs":1000}` and returns active cleanup claims, each with a new reclamation stamp. Once the caller has cleaned up a lane, `forget-fork` accepts `{"childRunId":"ID","reclaimedAtMs":1234}` and acknowledges only the current claim. Each command takes `--state state.sqlite --json`. Reservation records survive cleanup so fork IDs stay unique.

Use `create-root-fork` with a frame query to publish a root fork of a quiescent Smithers v1 run in SQLite. It accepts an optional `childRunId`, `rebinding` with a new `payload`, and `override` with a `stepKeyDigest` and replacement `result`. The transaction publishes the child, eligible attempts, copied journal and anchors, and its fork marker. It rejects live ancestry, compacted history, and unresolved irreversible attempts. Use `create-fork` to include `rebinding.children` with `from` and `to` run IDs and an optional replacement payload per child. Each carries only children spawned by the parent at or before the frame. Their own journal sequences determine the cut before the first deferred completion or cancellation, or at the edited successful attempt when one is selected. The root and carried children commit together. These commands publish database history. Use `provision-fork` to create the Jujutsu workspace before committing the database fork.

Pass the same frame request to `provision-fork --state state.sqlite --json --repository PATH --workspace-root PATH --jj PATH`. Supply absolute paths for the source Jujutsu workspace, a separate private workspace directory with mode `0700`, and the trusted Jujutsu executable. The response includes the new workspace and effect warnings. Blood resolves a snapshot to an exact commit, checks its tree out in the new workspace, and leaves the source checkout in place. The adapter uses a private Jujutsu configuration directory and the `Smithers <smithers@localhost>` identity for workspace commits.

After an interrupted attempt, pass `{"staleBeforeMs":1000}` to `reap-fork-lanes` with the same flags and configuration. It acknowledges a cleanup claim after removing the lane it owns. The `retry` field lists claims whose cleanup remains pending.

Use `write-audit`, `update-audit`, `pending-audits`, and `record-receipt` with `time-travel` and the same state flags to manage rewind evidence. An in-progress audit on an existing quiescent run fences new work. A failed audit restores its saved wait, and a completed audit clears that wait. Updates and compensation receipts retain the original audit ID. These commands persist recovery evidence for a rewind.

A root fork can also resume a compiled Blood workflow with action steps and pure system nodes. The recorded definition and payload must match the source, and the selected frame needs a preserved native state decision. The fork reuses completed attempts copied into its own journal and database rows, including an edited result when requested. A downstream step beyond the frame executes in the fork.

Use `archive-and-truncate` for the database portion of a rewind on a Smithers JS run or a compiled Blood run with action steps and pure system nodes. It takes a frame query and the current `owner` tuple. Provide `childOwners` for affected nonterminal attached runs and `receipts` for already completed compensations. The transaction archives each suffix under its old generation, advances the generation, restores the retained state and wait projections, and carries out the attempt repair. It returns the archived row count and the detached edges. The caller supplies the rewind ownership and any completed external work.

For an idle standalone Blood action workflow, pass `{"runId":"RUN"}` to `time-travel rewind-head --state state.sqlite --json`. Pass the returned object as `expected` to `time-travel rewind-workflow --state state.sqlite --json` along with a unique `auditId`, `runId`, and `frame`. The operation checks the head under the SQLite write lock, archives the suffix, restores the frame, and parks the run for ordinary worker admission. It refuses live leases, waits that need external resolution, cancellation, workspace snapshots, and crossed children or external effects. The same audit ID and request return the original receipt after a retry, including after the workflow has resumed. `workflow-drain` resumes the workflow from its retained attempts.

Use `recovery-plan` to read pending audits and the evidence for completing or rolling them back. It checks the exact archive generation when one was recorded and uses the surviving journal for older audits. A live run that advanced beyond a committed rewind is reported as `advanced`. Pass `{"id":"AUDIT"}` to `recover-terminal` to resolve the audit for an already terminal run when the evidence permits and external recovery work is clear. Both commands take `--state state.sqlite --json`.

## Frame provider streams

`model frames sse` and `model frames ndjson` read raw bytes from stdin and emit one JSON string per frame as it arrives. SSE handling supports multiline data, CRLF, and `[DONE]`. Use `--require-frame` for SSE streams that must contain a complete event. The defaults allow 4 MiB per record and 64 MiB per response. Use `--record-bytes` and `--response-bytes` to set limits, and `--chunk-bytes` to set the input read size up to 64 KiB. Errors carry a typed label without provider response content.

`model transcript` reads normalized model events as NDJSON and returns the assistant message and usage. It preserves the first settlement after the most recent retry and merges later usage. A stream that closes before settlement returns an `aborted` message with its partial text and argument evidence.

`model anthropic` decodes Anthropic Messages SSE into normalized event objects. Pipe its output to `model transcript` to inspect the resulting assistant message and usage. Fresh input, cache reads, cache writes and output update independently. Unreported input counters preserve earlier values. An explicit zero replaces a count. A null output count is invalid. A normally completed tool call requires a finite JSON object. Interrupted and truncated turns preserve the supplied fragments as transcript evidence, including partial calls stopped before a disconnect. The decoder stops reading at the provider's terminal message and bounds normalized output to 128 MiB. For HTTP 402, an explicit `out_of_credit` code is preserved. Other HTTP 402 failures report `quota_exceeded`. Error classification ignores quoted tool and field names in rejected requests.

`model anthropic-request [--native-deferred]` lowers a Smithers model request from stdin to an Anthropic Messages streaming body. It applies the pinned model defaults, thinking controls, cache breakpoints, and tool history rules. The flag enables deferred tool declarations on the pinned model allowlist. The command accepts up to 8 MiB of input and does not require a credential.

`model anthropic-send` reads the same request, sends it to `https://api.anthropic.com/v1/messages`, and emits normalized model events as they arrive. Use `model anthropic-complete` to return the folded assistant message and usage from the same route. Supply the key through `ANTHROPIC_API_KEY`. Blood uses system curl for TLS and conveys the key through the child's input pipe. Use `--curl ABSOLUTE_PATH` to select a trusted installation of curl. The transport performs one POST with a bounded response and stops when the provider settles.

`model cell` projects a settled reply's fenced Blood program from the same event stream. `code-mode DOCKER UNIX_SOCKET IMAGE_ID --model-turn --journal FILE --chain ID --link N` reads those events, validates the cell, and compiles and executes it through the gVisor boundary with the read-only tool catalog. Distinct Blood fences are joined in reply order. Identical blocks count toward the reply's block total and appear once in the program. An incomplete Blood fence or truncated reply fails before sandbox admission. Reusing the same chain and link reconciles the selected source and durable tool calls.

Use `--model-frame` with the same journal and address flags to receive a typed `transition` after a successful cell. `cell.ctx.Client.done` proposes `complete`, and `cell.ctx.Client.park` proposes `park` with a waiting reason. The first valid proposal is recorded as a durable tool reply, and later calls receive `run_completed`. A successful cell with no proposal returns `continue`. The frame profile grants the read-only catalog and the transition operation under its own journal identity.

`code-mode DOCKER UNIX_SOCKET IMAGE_ID --validate` compiles a Blood cell from stdin inside gVisor using the agent's guest context and capability profile. It returns `validated` or a typed failure with compiler diagnostics. The runner exits before the compiled program runs.

Use `agent-session step JOURNAL SESSION FRAME MAX_FRAMES DOCKER UNIX_SOCKET IMAGE_ID` to settle one frame from model events on stdin. The first frame is `0`, and the session pins a budget between 1 and 4096 frames. The session records each frame's source and catalog before launching it. Failed execution leaves the same frame pending for an exact retry. A successful execution commits its receipt and advances the cursor together. Repeating a settled frame returns its original receipt without launching a container.

`agent-session status JOURNAL SESSION` reports the phase, next frame, budget, pending retry, and the active park when present. A `continue` keeps the session ready while budget remains, and `complete`, `park`, and an exhausted budget stop frame admission. After the event, input, or quota condition has been resolved, the operator can run `agent-session wake JOURNAL SESSION PARKED_FRAME REASON EVENT_ID`. The exact waiting frame and reason must match, and the session must have budget left. A wake receipt is durable and a repeated event ID can replay only its original wake. The caller supplies each normalized model turn.

`agent-session model-step JOURNAL SESSION FRAME MAX_FRAMES ATTEMPT DOCKER UNIX_SOCKET IMAGE_ID [CURL]` reads a model request from stdin and asks Anthropic for the Blood cell. Each frame starts with attempt `0` and permits up to eight model attempts. Blood records the request identity before sending it and commits the response before compiling it in the sandbox. It records a successful validation before admitting execution. An exact retry reuses the recorded answer and compile result. If a reply contains an unusable cell or the compiler rejects it, supply a corrected request with the next attempt number. An unanswered model attempt carries a six-minute lease. The status command reports its expiry, after which the next attempt may replace it. A late answer cannot overwrite a replacement.

`agent-session drive JOURNAL SESSION MAX_FRAMES REASKS DOCKER UNIX_SOCKET IMAGE_ID [CURL]` reads the initial model request and drives multiple frames. `REASKS` sets the per-frame limit for correcting an incomplete or rejected cell. When a compile fails, the correction prompt includes the retained diagnostics. The driver appends the observed cell output to a bounded conversation and runs until it completes, parks, reaches its budget, or receives a failure. Repeat the same drive command with the same input to reuse retained model and sandbox receipts. After a park is woken, the driver includes that event ID in the next frame's prompt.

A fresh transport, rate-limit or provider-internal error ends the drive. Repeat the same command to advance to the next attempt with the same prompt. The driver can also replace an unanswered attempt after its six-minute lease expires. Both paths count toward the eight attempts per frame and preserve the separate `REASKS` allowance. If the eighth attempt ends in a model error, the response includes `"modelAttemptsExhausted": true`. The frame stays `ready` because it never executed. Stop polling this drive. Repeating it returns the saved error without a provider call. The driver replays terminal errors such as authentication failures. An active lease still blocks a second caller, and changing the input fails the fingerprint check.

## Detect installed harnesses

`harness detect` reports the twelve harness rows in Smithers RPC order, including the executable, version, local account signal, launch arguments, and model suggestions. Binary search uses configured absolute directories. Version probes run concurrently with a three-second timeout and an allowlisted environment per executable. `harness model-spec ID` returns the executable name and model flag used by that harness. `harness models ID` runs the locally installed OpenCode listing command for `opencode`, `opencode-kimi`, or `opencode-cerebras`. Model discovery adds the configured provider's allowlisted credentials, caps capture at 256 KiB and ten seconds, and returns up to 4,096 unique model IDs. `harness detect --fixture` and `harness models ID --fixture` read synthetic host facts from stdin for interoperability testing.

`integration error` renders a documented Smithers integration error from JSON. `integration signal` builds an event name and attribution, `integration parse-signal` checks the canonical form, and `integration event` validates an external event and projects its signal payload. `integration failure` converts provider-safe error data into the tagged failure consumed by `retry decide`. At the UTF-16 message length limit, the Blood projection preserves complete Unicode scalars.

`jj root|status|snapshot|restore --repo PATH --jj PATH [REVISION]` uses an explicitly selected Jujutsu executable, version 0.39.0 or later. `snapshot` returns the commit, change, and operation IDs for the same working-copy capture. `restore` accepts a commit ID, change ID, or working-copy alias. Commands that can snapshot or modify the checkout acquire the Smithers workspace and shared repository locks. The CLI currently targets local macOS and Linux workspaces.

`time-travel project-snapshots --state PATH --json` reads a run ID and optional inclusive cutoff from stdin. It projects committed snapshot and plan events into frame anchors for each lineage. A refresh resumes from existing anchors and publishes its changes in one SQLite transaction. Forks refresh through the selected frame. When a fork opens a Jujutsu lane, publication checks that the frame anchor and journal generation still match the evidence used to open it.

## Store workflow artifacts

Use `artifacts put --workspace PATH` to store raw stdin and return its SHA-256 digest as a JSON string. `artifacts get --workspace PATH DIGEST` writes the verified bytes to stdout. `has` returns a JSON boolean, and `find-missing --workspace PATH` reads a JSON array of addresses and returns distinct missing addresses in input order.

The store uses Smithers' `.flows/objects/xx/DIGEST` layout and accepts blobs up to 16 MiB. Supply an absolute existing workspace path whose components are directories. Publication uses private files, stable writes, and the pinned Smithers per-digest claim names. A competing lease can return `unavailable` after a bounded wait. An abandoned mutation claim requires recovery with writers stopped. The native CLI currently exposes local reads and publication. Blood hosts can also provide an HTTP transport for [shared artifacts, verified repair and publication checks](packages/artifacts/README.md).

## Run a compiled Blood workflow

A Blood host provides `smithers.workflow.Actions` to describe and invoke its compiled handlers. Each declaration pins an implementation version and whether an interrupted call is safe to repeat even if the old worker is still completing it. The runtime binds that declaration and the graph to a run before admitting work. It passes canonical JSON input and completed dependency values to each action.

The bundled example is a serial build-summary workflow. Run `database migrate` to initialize its SQLite database. Action observations go to an existing directory.

```sh
mkdir -p observations
printf '%s\n' '{"runId":"build-summary","hostId":"local-host","definition":{"name":"BuildSummary","steps":[{"node":{"id":"count","kind":"step","priority":0,"dependsOn":[]},"action":"count-lines","input":"compile\ntest"},{"node":{"id":"summary","kind":"step","priority":0,"dependsOn":["count"]},"action":"summarize"}]}}' \
  | dist/smithers-blood workflow-example /absolute/path/to/engine.sqlite observations
```

Omit `definition` on a later call to load the submitted graph and input from the database. Takeover uses the existing lease and liveness-evidence checks. A replacement worker replays committed outcomes and can adopt an interrupted replay-safe attempt under the same attempt number. An unresolved non-repeatable action requires operator resolution. A definition can set `"concurrency":{"steps":4,"agents":2}`. When every step is an ordinary replayable action, a completed step opens ready dependents while unrelated handlers continue. This streaming path returns outputs in persisted plan order. Serial execution reports outputs in settlement order. Mixed workflows run eligible independent batches in parallel and drive batches with irreversible actions, retry policies, or durable waits serially. Full Smithers workflow interpreter parity remains open.

Replay-safe steps can declare a `retry` policy using the same fields as `retry decide`. The runner restores the retry origin from the attempt history and derives the wake time from the recorded failure. A restart retains that wake time and its expiration window, including the stable jitter sample for that attempt. Admission checks the deadline again after SQLite grants the write transaction. Each permitted retry starts the next attempt number.

For a conditional step, set `when` to `{"step":"check","equals":true}` and include `check` in `dependsOn`. The guard compares the recorded output with the provided JSON value. Set `negate` to `true` to select the complementary arm when the subject has an output. The runner lists untaken steps in `skippedSteps` without admitting their actions or waits. A step downstream of a skipped dependency also skips unless it sets `allowSkippedDependencies` and at least one dependency produced a value. This supports joins over chosen arms. Native conditional definitions use the serial coordinator.

The SQLite worker renews the run's lease during a compiled action. A scoped task invokes its own executable with a bounded stdin request so each pulse owns its SQLite connection and C-string arena. The task tolerates transient writes within the 19-second lease budget and reserves one second for reconfirmation. It joins before the handler result can settle.

Compiled handlers can use `Call.interrupted()` or `Call.wait_interrupted()` to stop at a safe boundary after cancellation or lost ownership. The worker records a cancellation acknowledgement and retains previously completed outputs. If cancellation precedes replay, the replacement worker restores committed action results from stored attempts, using the latest attempt for a retried step. It keeps results already collected in this drive, leaves pending waits untouched and does not invoke handlers or reconstruct system steps without stored attempts. An interrupted attempt remains in its last recorded state. The settlement transaction checks cancellation and both owner fences before writing a new result or completion entry. Outside effects that require exclusive ownership need their own fence.

A step with action `system/wait-for` accepts input `{"name":"review"}` or an absolute `{"token":"…"}` addressed to the same flow and execution. At an unresolved wait, the worker commits the waiting token and releases its lease in the same transaction. The workflow command returns `status: "suspended"` and `waitingToken`. Submit that token with `deferred signal`, then call the workflow command again with the same run ID and host ID to resume. The first recorded value feeds dependent steps, including after a restart. A stored failure ends the workflow with its cause. This path requires the pinned engine migrations that include deferred consumption.

A `system/sleep` step accepts a relative `{"millis":1000}` or absolute `{"until":1798090366354}` deadline. A future deadline parks the run and returns `wakeAt` in epoch milliseconds. A later workflow invocation retains the first deadline and completes the timer once when it is due. Clock scheduling, firing, and cancellation record their state and journal facts together. The CLI re-drives timers on invocation or through a drain pass.

```sh
printf '{}\n' | smithers-blood workflow-ready --state state.sqlite --json
printf '{"hostId":"local-host"}\n' | smithers-blood workflow-drain state.sqlite observations
smithers-blood workflow-next-wake RUN --state state.sqlite --json
```

When draining an unowned pending or suspended run with a cancellation request, the engine can settle the saved run even if its handler version has changed. It checks the saved definition and input, acquires ownership and reads committed outputs without invoking the replacement handler. A local recovery can do the same for a cancelled running workflow only after proving that the stale owner died. A new heartbeat invalidates that proof. Cancellation preserves the original request time and the record of any unresolved attempt. New submissions and recovery that continues work still require the registered plan.

`workflow-submit STATE OBSERVATIONS` validates and records a run without acquiring its lease. It accepts `{"runId":"RUN_ID","definition":{...}}` and optional `parentRunId` and JSON `payload`. The response includes the recorded status and workflow key. Concurrent submissions of the same plan and parent converge on one run. A different plan, parent, or payload for the same run ID returns `plan_changed`. A later drain, watcher, or direct driver can pick up the pending run.

`workflow-child-submit STATE OBSERVATIONS` accepts `parentRunId`, `nodeId`, `payload`, and the child's `definition`. It derives the Smithers child execution ID from the parent execution, structural node address, callee, and canonical JSON payload identity. Repeating the same invocation returns the same attached run. The CLI admits the child for separate execution.

A compiled action step can set `"inputFrom":{"from":"STEP_ID","path":["result","0"]}` to use an earlier step's projected result as its input. The source must appear in `dependsOn`. An empty path uses the full result. A skipped source skips its consumer when the consumer allows skipped dependencies. A missing property returns `unresolved_reference` before the consumer's attempt starts, while a present JSON `null` reaches the action as input.

Use `"inputBindings":[{"at":["items","0"],"from":"STEP_ID","path":["result"]}]` to fill a nested input. Each `at` path selects a distinct existing `null` leaf in the step's `input`. The example fills the first array entry in `{"items":[null]}`. A step can use up to 256 bindings from its dependencies. The completed input must fit the 2 MiB JSON budget before the attempt is admitted.

A `system/child` step can use the same bindings under the `payload` field. For example, `"at":["payload","result"]` fills a field in the child input, and `"at":["payload"]` can replace a null child payload. The engine checks the compiled child definition before starting the parent and resolves the payload before deriving the child ID. Resuming a parked parent uses the committed predecessor outputs to find the same child.

A `system/input` step returns the canonical JSON payload recorded at admission. An explicit JSON `null` is valid and omitting the payload refuses a plan with a `system/input` step. Resuming by run ID uses the recorded payload.

A `system/succeed` step returns its JSON input. A `system/fail` step returns its JSON input through the typed failure channel, where a surrounding `system/catch` can recover it. Both steps accept predecessor bindings and run without invoking an action handler or recording an attempt.

A compiled step can use `system/child` with `input` containing the child's `definition` and JSON `payload`. Blood preflights nested definitions and binds their compiled action versions into the parent plan. It admits the child and releases the parent lease in one transaction. After a separate worker settles the child, the parent can resume with the child's ordered outputs or typed failure. Acknowledging parent cancellation requests cancellation for any unfinished attached children. Missing child state with an unsettled receipt quarantines the parent for inspection.

A `system/catch` step takes a `protected` child definition and payload, a `recovery` definition, and an optional error `tag` to match. The catch and race operators recognize stored human-task failures and invalid timer deadlines without rewriting earlier journal entries. A matching typed failure starts the recovery definition with that error as its payload. Success returns the protected outputs. A tag mismatch propagates the recorded failure. When a cause also contains a defect, recovery stays closed. The recovery definition can itself wait across worker restarts.

A `system/race` step runs up to 16 named child definitions. Its input has `members` in the form `[{ "name": "label", "child": { "definition": {...}, "payload": ... } }]`. Mode `race` takes the first decisive result. Mode `any` takes the first success or fails when every member fails. Mode `quorum` requires `count` successes and returns their outputs by name. Blood orders member results by their committed terminal revisions. The verdict and losing cancellation requests commit together. A cancelled, missing, or quarantined member encountered before a decisive result parks the parent under quarantine for inspection.

The readiness and drain commands accept a page `limit` and an optional `after` cursor. Continue with the returned `next` while present. The readiness query finds unclaimed native work with an exact recorded event or approval answer, a due timer or approval deadline, pending admission, or a cancellation request. Drain uses the normal claim path for each candidate and reports each run's status or error. If a drive cannot confirm lease cleanup, drain publishes the partial page and exits with a nonzero status. Concurrent drain processes can race a claim without executing the same attempt twice. The same host can watch continuously with `workflow-watch STATE OBSERVATIONS` and a JSON request such as `{"hostId":"local-host","pollMillis":250}`. It polls for eligible work, emits a JSON line when it tries a batch, and backs off on per-run failures. A watcher configured with `"recoverLocal":true` also checks stale owners with the same `hostId`. Use a host ID unique to a single PID namespace. The watcher requires a stale heartbeat and the local OS absence result before submitting the exact prior owner as evidence to the claim path. Recovery compares the original owner and heartbeat again before claiming. Automatic recovery requires the OS to report that the PID is absent, so PID reuse and unreaped owners can still require manual recovery. The watcher also clears stale unactivated claims when the exact claimant is absent in the same PID namespace. Pending runs then enter ordinary admission, and suspended runs retain their waiting state. Cross-host liveness needs an operator or an external supervisor. A failed drive releases its own lease. Unresolved irreversible actions, invalid results, and results exceeding the workflow output budget park under quarantine for operator handling. A watcher exits if it cannot confirm cleanup of its lease. A supervised restart can recover it when local recovery is enabled and the old PID is absent in the same namespace. If the old PID is reused, recovery requires a manual liveness decision. Released drives retry with a delay capped at 30 seconds. An event addressed to a released run can be delivered once the run registers the wait again.

A compiled host can set `effect_kind` on a non-replayable action to journal an irreversible crossing. The attempt and its intent commit before the handler runs. Successful settlement commits the result and its terminal boundary together. An observed failure or cancellation records `unknown` for the crossing. A killed or fenced worker can leave an open intent, and the runner refuses to call the handler again. The boundary uses the journal's existing output limits and redaction rules.

`workflow-next-wake` reads the run, pending completions, and pending clocks from one SQLite snapshot. It prints an epoch millisecond value when the host should check again or JSON `null` when it should wait for an external change. Active claim and lease deadlines take precedence over pending work. The wake time schedules a recheck and does not guarantee that a new worker can take ownership. A later execution still claims the run and checks its exact waiting evidence. Workflows configured with several step permits settle runnable independent ordinary actions before parking the run on a durable wait.

## Validate HumanTask answers

```sh
printf '%s\n' '{"request":{"kind":"select","options":["canary","stable"]},"value":"canary"}' \
  | smithers-blood human-task validate --json
printf '%s\n' '{"type":"object","required":["approved"],"properties":{"approved":{"type":"boolean"}}}' \
  | smithers-blood human-task validate-schema --json
```

Validation returns JSON with `accepted` and a `complaint` when the input fails the question or schema. It supports `ask`, `confirm`, `select`, `rank`, and `json` with the same bounded schema subset as Smithers. Both commands are read-only.

For an existing approval in a pinned Smithers engine database, a trusted local operator can record an answer with the exact token and their principal identifier.

```sh
printf '%s\n' '{"token":"…","value":true}' \
  | smithers-blood human-task answer --state state.sqlite --principal release-reviewer --json
```

The store checks the parked question's allow-list and token under the writer lock, then commits the first answer and its digest-only journal record together. Hosts composing the service supply a principal from their own authentication. The command records bounded JSON for the waiting engine to validate and resume.

A compiled workflow can ask a question with a `system/human-task` step. The step takes `name`, `kind`, and `prompt`, plus optional `options`, `schema`, `allowedPrincipals`, `maxAttempts`, and `timeoutMs`. The workflow returns the current approval token and its deadline when present. The watcher and drain resume the workflow when a timely answer is recorded or its durable clock is due. The answer must be recorded before the deadline. The runner persists each accept or reject decision with the consumed answer. On replay it restores that decision and any rejection message from the engine database. Refused answers open a new token under the original deadline. An accepted answer becomes the step's output. Workflows can reuse a task name with identical question inputs to replay the same answer.

## Evaluate capability policy

```sh
dist/smithers-blood permission evaluate --json <<'JSON'
{"capability":{"action":"fs:read","resource":"src/main.blood"},"rulesets":[[{"effect":"allow","pattern":{"action":"fs:read","resource":"src/**"}}]]}
JSON
```

The command returns an `allow`, `ask`, or `deny` decision for an exact capability. Matching rules are applied in order. The first ruleset is configured policy, and its effective denial vetoes later rulesets. Private network access requires an explicit `net:private` allow. Filesystem allows must match both the original path and its lexical form when those differ. A restriction can match either. The evaluator denies invalid paths and requests that exceed its cumulative matching budget. The CLI evaluates policy without invoking the capability.

`permission authorize --json` accepts an agent catalog request and one ordered ruleset, for example `{"request":{"name":"read-source","slot":{"chain":"review","link":0,"ordinal":0},"capabilities":["fs:read:src/**"]},"rules":[{"effect":"allow","pattern":{"action":"fs:read","resource":"src/**"}}]}`. It authorizes exact and wildcard claims. A restrictive rule that might overlap a wildcard claim can raise the decision. A rule must cover the whole claim to relax it. Any denied claim takes precedence over approval required. An empty direct request claims whole authority. Agent call sites can skip authorization for catalog entries that declare no external capabilities. Wildcard filesystem claims preserve restrictions that overlap the normalized path and deny unresolvable paths. A wildcard claim that includes private networking also needs an explicit grant for that subset. The preview accepts policy on standard input. A host that invokes tools supplies trusted policy and authorizes the actual call slot. A successful decision includes the tool name, call slot, claims, and the prepared policy digest.

## Run Blood Code Mode

The agent’s Blood cell runtime compiles and runs one Blood 0.0.30 source file in a fresh Linux gVisor container. The separate read-only [CI query commands](packages/codemode/README.md) use Anomaly Code Mode by default. It requires a Docker daemon with `runsc` and the cgroup v2 CPU, memory, swap, and PID controls enabled. The operator supplies an absolute Docker executable, a local Unix socket, and the ID of a trusted image built from `sandbox/Containerfile`. [gVisor Docker setup](https://gvisor.dev/docs/user_guide/quick_start/docker/)

```sh
docker build --platform linux/amd64 -f sandbox/Containerfile -t smithers-code-mode sandbox
image_id=$(docker image inspect --format '{{.Id}}' smithers-code-mode)
dist/smithers-blood code-mode /usr/bin/docker /var/run/docker.sock "$image_id" < program.blood
```

The source defines `cell.main` in a package with standard I/O and clock capabilities. The host accepts up to 64 KiB of UTF-8 source and captures up to 64 KiB of raw combined output. The guest has a read-only image, bounded writable scratch, and no network or host directory mounts. The guest timer covers compilation and execution. After verifying removal, the host disarms its watchdog and waits for it to exit. If cleanup fails, the client disappears, or the 30-second watchdog deadline expires, the watchdog attempts removal independently while the Docker daemon remains reachable. The command reports completion, compile or program failure, output overflow, or termination as JSON. Pass `--tools` after the image ID to enable the example read-only tool channel. A cell can create `cell.ctx.Client.new()` and call `client.call("echo", value)` or `client.call("count-lines", value)` in order. Replies carry either a JSON value or a typed refusal. A compiled host injects `ReadOnlyTools` and supplies the cell's explicit grants. The channel accepts at most 16 calls with 8 KiB per frame, under the same guest timer and total output budget. Add `--journal /absolute/path/to/tool-replies.sqlite --chain ID --link N` to pin the source, the host catalog revision, and the exact grants for a link. The host commits each bounded reply in a private SQLite file before returning it to the cell. A retry of the same link reuses recorded replies in order and refuses a different request at an occupied ordinal. The journal contains plaintext results and requires a private database file in an operator-controlled directory. Use tools whose replies may be persisted. A process crash before commit can repeat read-only work. Transient tool failures leave the slot open, and a resource-killed replay can be retried. Full agent catalog integration remains open. [Docker attach streams](https://docs.docker.com/reference/cli/docker/container/run/#attach)

Use `--system-tools --journal PATH --chain ID --link N` to call `sys/now` and `sys/random` from the cell. The host provides epoch milliseconds and a uniform unit sample, and the journal commits both before the cell receives them. Replays and concurrent workers receive the stored values. This mode builds the cell with standard I/O as its sole package capability, so programs obtain wall time and entropy through the host tool channel. The example `echo` and `count-lines` tools are also available.

To give a cell access to run status, use `--run-status-tools --journal LEDGER --chain ID --link N --state STATE --policy POLICY`. Supply absolute paths for the state database and tool journal. The policy file contains `{"rules":[...]}` and must reside in an operator-controlled directory. A cell calls `runs/status` with `{"runId":"RUN_ID"}` and receives that identifier and its status. The host checks `fs:read` for the resolved database path and binds authorization to that call's coordinates and the loaded policy. Approval-required exits leave the current slot open. Update the host policy and retry the same link to continue from its committed prefix. A settled denial or successful read replays from the journal even after policy changes. Use a new link to apply current policy to a settled call. The winning reply and its policy digest are recorded in one transaction. Use an operator-owned policy directory and express filesystem rules against the resolved state path. The broker checks file permissions and resolves that path at startup. The host captures the database file identity at startup and checks the same identity before and after a fresh read. Keep the state path and its parent directories under operator control. A replacement database requires a new link.

## Read a Control run summary

```sh
dist/smithers-blood control summary RUN_ID --state /absolute/path/to/engine.sqlite --json
```

The read-only projection accepts both Control-owned run summaries and engine-owned flow state. The snapshot includes persisted launcher, lineage, fork, wait, and resume facts where available. Attached approval waits can mark a nonterminal ancestor as waiting for approval. Detached spawn edges do not propagate that wait to the spawning run. Cancellation attribution uses the first named request or the nearest causally eligible ancestor. A run with anonymous evidence and no eligible ancestor reports an engine cancellation.

## Request a Control cancellation

```sh
printf '%s\n' '{"principal":{"id":"operator","kind":"local"},"reason":"Stop this release"}' \
  | smithers-blood control cancel RUN_ID --state state.sqlite --json
```

The local command records a durable request and its operator attribution in the same SQLite transaction. The caller supplies the local principal, and the store timestamps it. Existing requests retain their original attribution. A settled run returns its terminal status. An owner or the workflow watcher then acknowledges a new request through the normal run transition.

## Deliver a durable event

```sh
smithers-blood deferred signal --state state.sqlite --json < signal.json
smithers-blood deferred get --state state.sqlite --json < token.json
```

A signal carries a durable deferred `token`, a JSON `value`, and optional JSON `metadata`. The local SQLite adapter accepts an exact registered event wait, with no pending cancellation. It commits the first value and its digest-only journal record together. A duplicate while the wait is active returns the recorded winner. A get request takes only the token and can read the winner after the wait changes. This command records delivery; resuming a parked workflow is a separate operation.

## Derive a Control health status

```sh
dist/smithers-blood control health --json < observation.json
dist/smithers-blood control incarnation --json < run-summary.json
dist/smithers-blood control run-status RUN_ID --state /absolute/path/to/engine.sqlite --json
dist/smithers-blood control run-status --state /absolute/path/to/engine.sqlite --json < run-summary.json
```

Pass the authoritative subject state, incarnation, current time and update time together with the latest observation or a list of recorded observations. The projection applies the pinned Control precedence rules and selects evidence by evidence sequence, then by journal sequence. The result carries observation provenance and distinguishes stale evidence from a current reading. The incarnation command derives the same opaque identity from a Control run summary as Smithers JS. The run-status command reads the summary and its journal in one SQLite snapshot. With a summary on standard input, it projects that summary against the durable journal. It excludes monitor and notification bookkeeping from execution progress and ignores invalid observations or evidence from another incarnation. Live probe scheduling and remote Control transport remain open.

## Inspect engine runs

```sh
dist/smithers-blood runs get RUN_ID --state /absolute/path/to/engine.sqlite --json
dist/smithers-blood runs list --state /absolute/path/to/engine.sqlite --json --status running --limit 25
dist/smithers-blood runs count --state /absolute/path/to/engine.sqlite --json --parent RUN_ID
```

These commands read the engine's `flows_runs` table through an injected RunStore and a read-only SQLite connection. Output uses durable statuses such as `pending` and `suspended`, with nullable owner, claim, cancellation, and lineage metadata. Queries project only lifecycle metadata. The SQLite reader supports the original table and the lineage columns added later. It rejects database paths that traverse symlinks. Use the resolved path on hosts where paths such as `/tmp` are symlinks. The default reader participates in SQLite locking and reads committed WAL records. Depending on SQLite and the filesystem, opening a WAL-format database can require existing sidecars or a writable directory even when the main database is opened read-only. SQLite can create and leave WAL sidecars in the state directory.

Use `--snapshot` for an offline, checkpointed single-file copy that will stay unchanged for the entire read. It opens the copy with SQLite's immutable mode and refuses any adjacent WAL, shared-memory, or rollback-journal file. Keep the default mode for databases that a live engine may open. [SQLite read-only WAL behavior](https://www.sqlite.org/wal.html#read_only_databases)

`list` and `count` share the `--run-id`, `--status`, `--parent`, `--since`, and `--until` filters. Time bounds are inclusive epoch milliseconds. `list` defaults to newest first and 100 records, accepts `--sort oldest`, and reports truncation at the selected limit of up to 200. Only rows inside the requested page are decoded. `count` rejects both `--sort` and `--limit`. Cursor pagination and the Control journal's product-status projection are still open.

## Create a durable run record

```sh
dist/smithers-blood runs create RUN_ID --state /absolute/path/to/engine.sqlite --json < state.json
```

`runs create` inserts a pending record in an existing Smithers SQLite database and returns the committed timestamp and revision. The writer requires run-store migrations 1001 through 1003 and checks installed run-store and engine-store migration names against the pinned source. It preserves the admitted JSON text, checks depth, value counts and UTF-16 escape pairs, and caps standard input at 16 MiB. The checks include members shadowed by duplicate JSON keys. Workflow-specific state and execution admission are handled by the engine.

Use `--parent ID` for ancestry and `--lineage ID --round N` for a lineage round. The writer serializes lineage admission, enables foreign keys, and checks the engine's revision record within the insert transaction. Missing revision publication rolls the insert back. All SQLite constraints use the Smithers `constraint` category with an extended SQLite code. If the process exits after committing and before printing its response, check the run ID with `runs get` before retrying.

## Request cancellation of a run

```sh
dist/smithers-blood runs cancel RUN_ID --state /absolute/path/to/engine.sqlite --json
```

The command records a cancellation request for a pending, running, or suspended run. Add `--lineage` to request cancellation of every eligible round from any member of the lineage. It returns `CancelRequested`, `AlreadyRequested`, `Terminal`, or `NotFound`. Existing requests retain their timestamps. The writer verifies revision publication for every changed round before committing the batch. A database that stays busy for 1.5 seconds returns `persistence_failed` with SQLite code 5. The engine observes these requests and handles cancellation.

## Claim and activate a run

```sh
dist/smithers-blood runs claim RUN_ID --state /absolute/path/to/engine.sqlite --json < claim.json
dist/smithers-blood runs activate RUN_ID --state /absolute/path/to/engine.sqlite --json < activate.json
dist/smithers-blood runs abandon-claim RUN_ID --state /absolute/path/to/engine.sqlite --json < abandon.json
```

`claim.json` contains `claimant` with `hostId`, `pid`, and `nonce`, and `expected` with the last observed `status`, `owner`, and `heartbeatAtMs`. For a pending or suspended run, the expected owner and heartbeat are both null. A successful claim returns `claimedAtMs`. Send that value with the same claimant and expected snapshot to `activate`. To give up a reservation, send the claimant and `claimedAtMs` to `abandon-claim`. Blood commits the lease, run row, revision, and companion journal fact together.

## Recover an abandoned reservation or take over a run

```sh
dist/smithers-blood runs recover-claim RUN_ID --state engine.sqlite --json < recovery.json
dist/smithers-blood runs steal RUN_ID --state engine.sqlite --json < takeover.json
dist/smithers-blood runs claim-and-own RUN_ID --state engine.sqlite --json < takeover.json
```

The takeover input contains the `claimant`, the last observed `expected` run snapshot, and `nowMs`. For a takeover from another owner, supply `evidence` with `expectedOwner`, `checkedAtMs`, and `kind`. A recovery input instead names `staleClaimant`, `claimedAtMs`, and `observer`, with the same clock and evidence fields. The observer must use the same reading for `checkedAtMs` and `nowMs`. These commands validate caller-supplied evidence. Process and network observation belong to the caller.

`lease-expired` is valid across hosts. `cross-host-unreachable-stale` requires another host. `same-host-pid-dead` can displace a fresh lease when a same-host probe found the recorded owner's different PID gone. The other kinds require a heartbeat strictly more than 30 seconds old. Recovering a reservation always requires an expired grant and preserves the incumbent owner.

`steal` reserves the run for a later `activate`. `claim-and-own` commits the claim and activation together. A refused activation rolls back the reservation, any release of the prior lease, and the associated journal facts.

## Transition an owned run

```sh
dist/smithers-blood runs transition-owned RUN_ID --state /absolute/path/to/engine.sqlite --json < transition.json
```

```json
{"owner":{"hostId":"worker","pid":123,"nonce":"incarnation"},"toStatus":"cancelled","guard":{"cancelRequested":"present"}}
```

Set `guard.cancelRequested` to `present` or `absent` to require that cancellation state at commit. Supply optional `stateJson` as a JSON string containing the new run state. Restoring `pending` requires `guard.restorePending: true` and an exact match with the stored `stateJson`. Leaving `running` releases both the owner and any pending claim in the same transaction as the run update and release facts.

## Renew an existing lease or acknowledge cancellation

```sh
dist/smithers-blood runs heartbeat RUN_ID --state /absolute/path/to/engine.sqlite --json < owner.json
dist/smithers-blood runs reconfirm RUN_ID --state /absolute/path/to/engine.sqlite --json < owner.json
dist/smithers-blood runs acknowledge-cancel RUN_ID --state /absolute/path/to/engine.sqlite --json < owner.json
```

The input is `{"owner":{"hostId":"HOST","pid":123,"nonce":"INCARNATION"}}`. An optional `nowMs` overrides the wall-clock reading. Lease renewal rejects a supplied time more than 10 seconds ahead of the store clock. `heartbeat` renews the incumbent owner's lease, and `reconfirm` requires that no claimant has reserved that lease. Both return `Updated`, `NotFound`, or `FenceLost`. The writer checks the run row and SQLite consensus lease under one write lock and publishes the revision in the same transaction. A delayed pulse preserves the latest heartbeat. A divergent mirror that cannot advance to the lease's stamp rolls the renewal back.

An acknowledgement requires a running run, matching owner fields, and an outstanding cancellation request. It reports `{"acknowledged":true}` for a repeat from the same live owner, retaining the first receipt. The existing owner can come from a JavaScript worker.

## Persist and replay step attempts

```sh
dist/smithers-blood attempts put RUN_ID --step STEP_DIGEST --attempt 0 --state engine.sqlite --json < attempt.json
dist/smithers-blood attempts get RUN_ID --step STEP_DIGEST --attempt 0 --state engine.sqlite --json
dist/smithers-blood attempts list RUN_ID --state engine.sqlite --json --limit 100
dist/smithers-blood attempts survivors RUN_ID --step STEP_DIGEST --state engine.sqlite --json
dist/smithers-blood attempts admit RUN_ID --step STEP_DIGEST --attempt 1 --state engine.sqlite --json < admission.json
dist/smithers-blood attempts settle RUN_ID --step STEP_DIGEST --attempt 1 --state engine.sqlite --json < settlement.json
```

```json
{"owner":{"hostId":"worker","pid":123,"nonce":"incarnation"},"state":"running","startedAtMs":42,"meta":{}}
```

Each mutation checks the running run's persisted owner in the same transaction as the attempt change. First-writer-wins insertion compares retries by JSON value. Supply `--put-mode upsert` to replace an in-progress attempt. Repeat `--in-progress STATE` to set the in-progress states for the command. The default is `running`.

Use the same command options for `heartbeat`, `finish`, and `patch`. A heartbeat reads `owner`, `nowMs`, and optional `checkpoint`. A finish reads `owner`, terminal `state`, `finishedAtMs`, and optional `error`, `outcome`, and `meta`. A patch reads `owner` and a `patch` object with any of `checkpoint`, `error`, `outcome`, and `meta`. An omitted field retains its prior value on edits. Explicit JSON `null` persists as a value. Checkpoints default to 1 MiB per write, configurable up to 16 MiB with `--checkpoint-bytes`. Each other JSON field can store up to 32 MiB per write.

The read cursor uses the last returned `stepKeyDigest` and `attempt` as `--after-step` and `--after-attempt`. Follow `hasMore`, including after a short page. A page holds up to 256 rows and 128 MiB of JSON text. The read commands accept `--snapshot`. Rows above the native size ceiling return an error.

`attempts survivors` reports the earliest remaining attempt, its original start time, and the last attempt before the first gap. It reads one SQLite snapshot, so retry timing and numbering come from the same history. When no attempt survives within Smithers' cutoff of 32, it returns `{"survivors":null}`.

`attempts admit` creates a fresh running attempt and its `flows.engine.attempt-started` event in one write transaction. It requires both persisted ownership checks, a positive attempt number, and a lowercase SHA-256 step digest. A successful call reports `Started` with the journal sequence. A competing call returns `AlreadyRecorded`. An irreversible retry requires an idempotency key.

```json
{"owner":{"hostId":"worker","pid":123,"nonce":"incarnation"},"sourceId":"worker","lineageId":"lineage","tier":"compensable"}
```

Pass `keyed: true` when the action declaration supplies an idempotency key. A sealed action also supplies its lowercase SHA-256 `cacheKey` digest.

`attempts settle` reads an `admission` object with the same coordinates and exactly one JSON `outcome` or `error`. The owning incarnation commits the terminal attempt and its `flows.engine.attempt-finished` event together, after verifying the original start receipt. A typed failure uses the same tagged reason encoding Smithers JS reads. The write preserves an already recorded terminal result or an outcome captured at a side-effect boundary. Action execution, suspended attempts, and crash adoption still need engine support.

## Read a sealed step result

```sh
printf '%s\n' '{"keyDigest":"KEY","recordedBy":{"runId":"RUN","eventSeq":4},"maxAgeMs":30000}' \
  | dist/smithers-blood step-cache get /absolute/path/to/engine.sqlite --json
```

Omit `recordedBy` to read the mutable cache head. A lookup with a provenance reads the exact ledger row when present and consults the head only when that row is absent. An expired ledger row is a miss. The reader uses one SQLite snapshot and preserves the bounded, inert result and metadata JSON.

`step-cache put STATE --json < entry.json` records immutable provenance and arbitrates the mutable head in one transaction. The input is a cache entry with `keyDigest`, `result`, `meta`, `createdAtMs`, `recordedRunId`, and `recordedEventSeq`. `import-head` takes the same input and changes only the mutable head. `evict` reads a `keyDigest` and optional `ifRecordedBy` with `runId` and `eventSeq`. `sweep-expired` reads `olderThanMs` and removes expired heads while preserving recorded history.

`step-cache rebuild-heads STATE --json < candidates.json` replaces all heads with the selected immutable ledger rows in one transaction. Each candidate supplies `keyDigest`, `recordedRunId`, and `recordedEventSeq`. Missing ledger rows are skipped, and duplicate keys are refused before the transaction starts. Shared caches and reference-aware ledger reclamation remain open.

## Replay committed journal entries

```sh
dist/smithers-blood journal entries RUN_ID --state /absolute/path/to/engine.sqlite --json --after 10
dist/smithers-blood journal entries RUN_ID --state /absolute/path/to/engine.sqlite --json \
    --companion run-store --event-type flows.consensus.activated --order desc --limit 20
dist/smithers-blood journal checkpoint RUN_ID --state /absolute/path/to/engine.sqlite --json
```

`journal entries` reads the pinned journal schema and returns the stored event data and `hasMore`. Ascending order is the default. `--after` is an exclusive lower bound in either order. Repeat `--event-type` for up to 64 exact kinds. The page supports up to 10,000 entries and 32 MiB of text fields, with a 16 MiB text limit per entry. The read connection also sets a 17 MiB SQLite row limit to allow encoding overhead. Request a smaller page on `page_byte_limit`. An entry that individually exceeds the cap returns `entry_byte_limit`. [SQLite size limits](https://www.sqlite.org/limits.html)

The reader sees the events and compaction floor in one SQLite snapshot. Journal operation errors are JSON on standard error. A cursor cut off by compaction reports `compacted` with `checkpointSeq`. In descending order a page with a matching lookahead entry can still be complete above the floor. Read `journal checkpoint` to get the latest stored state, then resume `journal entries` after that checkpoint's sequence. A run without a checkpoint returns `{"checkpoint":null}`. The checkpoint response accepts up to 16 MiB of state text. A larger checkpoint returns `checkpoint_byte_limit`, so resyncing from that checkpoint requires Smithers JS.

`--companion` derives the same UTF-8 digest-based stream ID as Smithers JS. `--snapshot` uses the same stable-file mode as `runs get`.

`journal follow RUN_ID --state PATH --json [--after SEQ] [--limit N] [--companion STREAM]` emits one JSON entry per line in ascending sequence order. It replays committed history, then polls the live database once per second. Reconnect with the last sequence you processed. When compaction makes that cursor too old, the command exits with `compacted` and `checkpointSeq` on standard error. Apply the checkpoint before following again. The command observes SQLite commits and compaction across processes. Smithers JS also detects in-process sink losses through its local subscription service.

## Inspect time-travel effect evidence

```sh
dist/smithers-blood journal effects RUN_ID --state /absolute/path/to/engine.sqlite --json [--after SEQ]
```

The command reads the retained effect-boundary suffix from one SQLite snapshot and returns one record per effect at its latest legal state. Inherited effects retain their original run ID. The projection refuses a compacted cursor, incomplete history, corrupt boundary payloads, and conflicting identities or terminal records. This projection supplies evidence for time travel.

```sh
dist/smithers-blood journal assess-effects RUN_ID --state /absolute/path/to/engine.sqlite --json [--after SEQ] [--target-change ID] [--whole-repo --target-operation ID]
```

The preflight classifies each crossed effect in journal order. It looks up sealed results in the step cache and checks the selected frame's Jujutsu pointers for workspace restoration. A compiled host can inject `CompensationHandlers` to refine the verdict for a completed irreversible effect with matching evidence. The CLI has no registered compensation handlers. Rewind execution and rollback remain open.

## Append a fenced journal event

```sh
dist/smithers-blood journal append RUN_ID --state /absolute/path/to/engine.sqlite --json < event.json
```

```json
{"owner":{"hostId":"worker","pid":123,"nonce":"incarnation"},"event":{"sourceId":"worker","sourceSeq":3,"eventType":"workflow.step","payload":{"step":"build"}}}
```

Use the current persisted ownership tuple. An omitted `sourceSeq` allocates the next durable sequence for the source. Use an explicit sequence for retryable writes. Reusing one with the same canonicalized, redacted content returns the original receipt, even after compaction. Content conflicts return `idempotency_conflict`. Set `dedupe` to `identity` only for a producer that defines retries by identity alone.

The native redactor masks structured credential fields and conservatively masks whole strings that contain recognized credential markers. Matching the upstream redactor’s full free-text behavior remains open, so free-text events can persist differently across the two writers.

## Publish a replay checkpoint

```sh
dist/smithers-blood journal save-checkpoint RUN_ID --state engine.sqlite --json < checkpoint.json
```

```json
{"owner":{"hostId":"worker","pid":123,"nonce":"incarnation"},"seq":10,"state":{"cursor":10}}
```

The sequence must identify a committed event above the current compaction boundary. A valid repeat replaces that checkpoint's state before compaction. The writer preserves up to 16 MiB of admitted replay JSON and checks the lease, event, and compaction boundary in the same transaction. Use `journal checkpoint` to read the latest committed checkpoint.

## Compact journal history

```sh
dist/smithers-blood journal compact RUN_ID --state engine.sqlite --json < compact.json
```

```json
{"owner":{"hostId":"worker","pid":123,"nonce":"incarnation"},"upTo":10}
```

Omit `upTo` to use the latest checkpoint. Compaction requires the current lease and preserves the checkpoint event and everything after it. It archives earlier events' retry identities and fingerprints, drops their payloads and older checkpoints, and advances the floor in one transaction. The receipt reports `runId`, `checkpointSeq`, and `deleted`. Repeating compaction at the current floor returns `deleted: 0`.

The one-shot CLI has no registered streams. Separate readers can finish an open SQLite snapshot and may see a `compacted` response on their next page. Use `journal checkpoint` to recover the replay state. For opt-in post-append maintenance, add a `compaction` object with `entryThreshold`, `captureSeq`, and the caller's checkpoint `state` to the append request. Once a fresh append crosses the threshold, the journal accepts capture state only at the observed durable tail. The checkpoint and its compaction commit in one transaction under the current owner and reader gates. The response contains the committed `receipt` and a separate `maintenance` result. Long-lived streaming-reader registration and automatic retry throttling remain open.

## Derive durable step keys

```sh
dist/smithers-blood keys canonical < value.json
dist/smithers-blood keys derive < value.json
dist/smithers-blood keys scope < allocation.json
dist/smithers-blood keys invocation < invocation.json
```

The key commands accept JSON on standard input. `scope` accepts `kind` (`action` or `internal`), `name`, and optional `idempotency` and `site`. `invocation` accepts `runId`, a nonnegative safe-integer `ordinal`, `tier` (`unsealed`, `compensable`, or `irreversible`), and optional `parentScope`. The canonicalizer sorts object keys by UTF-16 code units. `derive` hashes that canonical JSON using the version-one key format. Input is limited to 2 MiB, 128 levels and 100,000 value slots. This CLI works with JSON data. Compatibility with JavaScript-only input types and sealed-action declaration keys remains open.

## Decide an attempt retry

```sh
dist/smithers-blood retry decide < failure.json
```

```json
{"policy":{"initialMs":5000,"factor":2,"maxMs":300000,"expirationMs":7200000},"attempt":2,"elapsedMs":6000,"error":{"_tag":"ProviderError","code":"overloaded","retryAfterMillis":15000}}
```

Supply `elapsedMs` since the first surviving attempt to apply the durable expiration window. The decision returns `RetryAfter` with `delayMs`, or `GiveUp` with `nonRetryable`, `exhausted`, or `expired`. Provider hints can raise a delay up to the policy and expiration caps. Supply `random` for repeatable decisions or use `--jitter` to sample the injected random service. This command makes the decision without scheduling another attempt.

## Derive the next workflow round

```sh
dist/smithers-blood rounds id < round.json
dist/smithers-blood rounds next < handoff.json
```

`rounds id` takes `rootExecutionId` and `ordinal`. Round zero uses the original execution ID. Later rounds derive their IDs from the root and ordinal, so a restarted worker derives the same ID. `rounds next` takes `round`, `flowName`, and an optional `maxRounds`. A budget of one admits round zero and refuses the first handoff.

## Verify

```sh
blood test
blood test -k 'budget agrees with checked addition' --fuzz 10000
blood test -k 'frontmatter recognizes generated fence boundaries' --fuzz 10000
blood test -k 'admission agrees with independent eligible-candidate selection' --fuzz 10000
blood test -k 'run metadata validation follows the independent tuple and UTF-16 rules' --fuzz 10000
blood test -k 'run create state budget matches independent flat-array counts' --fuzz 10000
blood test -k 'run create accepts only paired surrogate escapes' --fuzz 10000
blood test -k 'cancellation miss classification preserves terminal status and request times' --fuzz 10000
blood test -k 'lineage cancellation misses keep the latest live request or latest terminal state' --fuzz 10000
blood test -k 'lease reading admission matches the signed safe-integer oracle' --fuzz 10000
blood test -k 'journal compaction compares the exclusive cursor with the retained floor' --fuzz 10000
blood test -k 'journal durable sequence allocator reserves the upstream sentinel' --fuzz 10000
blood test -k 'journal durable sequence allocator reserves the upstream sentinel' --seeds 62591:1000
blood test -k 'claim freshness matches the signed comparison at the cutoff' --fuzz 10000
blood test -k 'claim freshness matches the signed comparison at the cutoff' --seeds 62983:1000
blood test -k 'owned transition cancellation guard uses request presence, including time zero' --fuzz 10000
blood test -k 'owned transition cancellation guard uses request presence, including time zero' --seeds 63107:1000
blood test -k 'attempt JSON comparison preserves array order and optional null under reordering' --fuzz 10000
blood test -k 'attempt JSON comparison preserves array order and optional null under reordering' --seeds 65927:1000
blood test -k 'attempt survivor continuation agrees with a checked successor' --fuzz 10000
blood test -k 'attempt survivor continuation agrees with a checked successor' --seeds 70163:1000
blood test -k 'checkpoint publication excludes every sequence at or below the retained floor' --fuzz 10000
blood test -k 'checkpoint publication excludes every sequence at or below the retained floor' --seeds 66371:1000
blood test -k 'takeover evidence requires the exact owner time and host relationship' --fuzz 10000
blood test -k 'takeover evidence requires the exact owner time and host relationship' --seeds 69379:1000
blood test -k 'compaction reader cutoff keeps the next unread event available' --fuzz 10000
blood test -k 'compaction reader cutoff keeps the next unread event available' --seeds 69919:1000
blood test -k 'canonical object order follows UTF-16 with last duplicate member retained' --fuzz 10000
blood test -k 'canonical object order follows UTF-16 with last duplicate member retained' --seeds 70477:1000
blood test -k 'retry hints and jitter stay within the persisted expiration window' --fuzz 10000
blood test -k 'retry hints and jitter stay within the persisted expiration window' --seeds 70783:1000
blood test -k 'attempt digests have exactly 64 lowercase hexadecimal bytes' --fuzz 10000
blood test -k 'attempt digests have exactly 64 lowercase hexadecimal bytes' --seeds 70919:1000
blood test -k 'settlement preserves one encoded outcome or typed failure' --fuzz 10000
blood test -k 'settlement preserves one encoded outcome or typed failure' --seeds 71143:1000
blood test -k 'round advancement preserves safe ordinals and never opens the budget boundary' --fuzz 10000
blood test -k 'round advancement preserves safe ordinals and never opens the budget boundary' --seeds 71411:1000
blood test -k 'workflow dispatch consults terminal evidence before permitting an action' --fuzz 10000
blood test -k 'workflow dispatch consults terminal evidence before permitting an action' --seeds 71713:1000
blood test -k 'cancellation restores only unambiguous successful outcomes' --fuzz 10000
blood test -k 'cancellation restores only unambiguous successful outcomes' --seeds 71713:1000
blood test -k 'action lease budgets reserve a bounded reconfirmation at the tolerance cutoff' --fuzz 10000
blood test -k 'action lease budgets reserve a bounded reconfirmation at the tolerance cutoff' --seeds 72139:1000
blood test -k 'guarded attempt settlement refuses only an observed cancellation' --fuzz 10000
blood test -k 'guarded attempt settlement refuses only an observed cancellation' --seeds 72361:1000
blood test -k 'retry wake is derived from the recorded finish and respects expiration' --fuzz 10000
blood test -k 'retry wake is derived from the recorded finish and respects expiration' --seeds 71979:1000
blood test --asan -k 'SQLite transient binding owns text'
python3 test/catalog_e2e.py dist/smithers-blood
python3 test/discovery_e2e.py dist/smithers-blood
python3 test/scheduling_e2e.py dist/smithers-blood
python3 test/run_store_e2e.py dist/smithers-blood
python3 test/run_create_e2e.py dist/smithers-blood
python3 test/run_cancel_e2e.py dist/smithers-blood
python3 test/run_ownership_e2e.py dist/smithers-blood
python3 test/run_claim_e2e.py dist/smithers-blood
python3 test/run_recovery_e2e.py dist/smithers-blood
python3 test/attempt_store_e2e.py dist/smithers-blood
python3 test/attempt_admission_e2e.py dist/smithers-blood
python3 test/journal_e2e.py dist/smithers-blood
python3 test/journal_append_e2e.py dist/smithers-blood
python3 test/journal_compaction_e2e.py dist/smithers-blood
python3 test/keys_e2e.py dist/smithers-blood
python3 test/retry_e2e.py dist/smithers-blood
python3 test/round_e2e.py dist/smithers-blood
python3 test/workflow_e2e.py dist/smithers-blood
bash verify/check.sh
```

The default run checks one model at a time. Use `PROOF_JOBS=2 bash verify/check.sh` to match CI. Each worker gets a private importer and compiled model. A failure in either worker fails the batch after both logs are collected. Run `bash verify/check_manifest_test.sh` to check invalid, duplicate and case-mismatched registrations without installing Lean. Run `bash verify/check_workers_test.sh` to exercise each failure stage, deterministic diagnostics and worker cleanup on interrupts.

The verification script compiles every model with Lean 4.35.0 and warnings treated as errors. A separate importer checks the expected theorem count and inspects transitive axiom dependencies. The audit accepts only `propext`, `Classical.choice` and `Quot.sound`. An extra axiom and a mismatched theorem count must both fail the audit. The bundled `leanchecker` rechecks each compiled model. Set `LEAN_BIN` to point to the Lean installation. [Lean 4.35.0 release notes](https://lean-lang.org/doc/reference/latest/releases/v4.35.0/)

The Lean 4.35.0 proof models `reserve` in `packages/core/src/catalog.blood`. Each successful step consumes one entry and charges the serialized value's byte length plus one. The proof covers one step, intermediate `u64` additions, and any finite sequence of admitted entries. The seeded Blood test compares the production function with checked addition, including overflowing sums. The model assumes the byte count passed to `reserve` is correct. The replay codec preserves raw JSON spans for schemas and warning causes, so its byte counts can differ from JavaScript's reserialization of those values. The proof covers the budget transitions.

`DiscoveryBounds.lean` models the depth guard in the directory walker, cursor bounds in the fence scanner, and EOF admission for a capped prefix. Native tests exercise those guards against a real filesystem, including an exact-length frontmatter document, a capped look-alike, an oversized entry, symlinks, and a FIFO. The proof assumes valid decoded UTF-8 and the operating system's descriptor semantics.

`Scheduling.lean` models the guards and arithmetic in `decide` and the dependency counter in `Graph.settle`. It proves permit bounds, the agent subset invariant, saturation and exact score arithmetic, and the last-dependency condition. It assumes that the input limits and scores passed validation and that the coordinator applies each predecessor settlement once. The coordinator tests check those refusals and compare native admission and trace output with independent reference implementations.

`RunMetadata.lean` models `owner_tuple`, `owner_matches`, the identifier byte prefilter, and the page lookahead. It proves complete fencing tuples for running rows, absence of owners on other statuses, refusal of partial identities, and the 201-row lookahead bound. The model assumes a validated UTF-8 value and SQLite's typed column interface. Native fixtures exercise the pinned SQLite schema with an open WAL writer and offline copies, observe committed rows while excluding uncommitted writes, and check refusal of malformed metadata. The SQLite binding test releases the Blood arena before stepping the prepared statement, then verifies that SQLite retained its own text copy. On the development Mac, the system ASan runtime stalled before the test entry point. Running with `BLOOD_CC=/opt/homebrew/opt/llvm@23/bin/clang BLOOD_TEST_CC=clang` passed.

`RunCreate.lean` proves properties of the source and revision guards in `revision_published`, the strictly increasing round check in `lineage_admitted`, and the escape range rules in `paired_json_escapes`. The rollback model assumes that the transaction commits only after publication, and that readers see committed transactions. The round model assumes a lineage without concurrent deletions. Native tests use hand-transcribed fixtures from the pinned migrations to exercise revision triggers, generated columns, a busy writer, rollback after publication failure, and competing lineage inserts.

`RunCancel.lean` models the guarded update in `write_cancel`, the outcome fold in `merge_miss`, and the target count in `verify_lineage`. It proves that terminal runs and earlier requests are immutable under the guarded update, and that the most recent live request in round order wins the outcome fold. The count lemma assumes the SQL join supplies one correct publication verdict per distinct target. The native tests exercise that join, competing requests, a busy writer, preservation of owner and claim metadata, and rollback after missing or partial revision publication.

`RunOwnership.lean` models timestamp admission in `lease_time_valid`, the paired `max` updates in the SQLite consensus strategy and `mirror_heartbeat`, and first-receipt preservation in `write_acknowledgement`. It proves monotonicity, equal timestamps from a consistent starting pair, and preservation on a refused fence or publication. The model assumes SQLite rolls back an uncommitted write transaction. Native tests exercise concurrent pulses, losing a fence, reserved claims, mismatched mirrors and failed revision publication.

`RunClaim.lean` models `heartbeat_fresh`, the claim admission guards in `claim_run` and the two comparisons in `activate_run`. It proves that two claimants cannot acquire the same reservation, the wrong grant cannot activate, a changed snapshot preserves the previous owner, and a failed commit leaves the original state and journal intact. The model assumes SQLite serializes writers, returns the stored tuples and rolls back uncommitted writes. Native fixtures use competing processes, generated snapshot and lease combinations, and a trigger that forces journal publication to fail.

`RunRecovery.lean` models the evidence and clock checks, the two lease observations in a takeover, the exact-grant recovery guard, and publication of ownership facts. It assumes accurate caller-supplied liveness observations and SQLite transaction isolation and rollback. Native fixtures exercise concurrent claim recovery, a killed fixture process, journal failure after a lease change, and generated heartbeat and host combinations.

`RunTransition.lean` models the outcome order in `transition_run`, cancellation presence, exact state comparison for pending restore, and atomic release. The model assumes the injected strategy supplies the lease result and SQLite provides bytewise comparison and transaction isolation. Native fixtures test a suspended claim, a terminal transition with two release facts, and rollback when SQLite rejects the second fact.

`AttemptStore.lean` models the owner and state checks in `put_attempt_in` and `edit_attempt_in`, monotonic heartbeat and field preservation in `write_attempt_edit`, and the exclusive cursor and lookahead in `read_attempts`. The model assumes SQLite's write isolation, atomic commit, and the strict order of the composite attempt key. The native fixture exercises competing writers, rollback, stored JSON null, and generated pages checked against an independent sorted-key oracle.

`AttemptSurvivors.lean` models the prefix cutoff and contiguous scan in `read_attempt_survivors`. It assumes SQLite supplies attempts in their stored numeric order from one snapshot. Native tests compare the scan with a first-missing-attempt oracle and exercise uncommitted updates and a long contiguous history. The interop fixture compares the result with the pinned JavaScript point-probe fallback for positive attempt numbers.

`AttemptAdmission.lean` models the ownership checks, irreversible retry guard, and atomic publication in `start_attempt`. It assumes one SQLite write transaction covers both stores and that the journal writer accepts only a fresh receipt. Native tests exercise readers with an open WAL snapshot, competing admissions, a stale consensus lease, and rollback when the journal rejects publication or already has that producer identity. The pinned JavaScript attempt store reads the resulting attempt and its journal recognizes a re-emission as a duplicate.

`AttemptSettlement.lean` models the choice of a typed outcome in `settlement_fields` and the guards and atomic publication in `settle_attempt`. It assumes SQLite preserves the read snapshot through commit and the journal verifies the original start receipt. Native and upstream fixtures exercise terminal replays, aborted settlement, preservation of recorded crossing output, a superseded incarnation, and settlement with a compacted start receipt.

`JournalEntries.lean` models the compaction predicate, the sequence-only lookahead, the byte debit and the sorted checkpoint selection. It assumes the SQL statements read one snapshot and give the matcher the correct event set. Native tests compare ordered, filtered pages with an independent oracle and exercise compaction, WAL visibility, corrupt JSON and byte limits.

`AgentAuthorization.lean` checks that a partial match cannot relax a restriction, a whole match can replace an earlier rule, and denial wins over approval across claims. It assumes the capability predicates supply the coverage and overlap results. The native fixture covers exact and wildcard decisions, and `test/authorize_upstream.ts` compares 512 results with the pinned agent authorizer using seed 78617 and checks that native decisions are at least as restrictive.

`PermissionPolicy.lean` checks private-network opt-in, the two path forms, the configured denial veto, the glob progress rank, and the arithmetic used to charge the match budget. The glob language is checked by a separate dynamic-programming implementation, and `test/permission_upstream.ts` compares 512 verdicts with the pinned Smithers permission evaluator using seed 78539.

`JournalFollow.lean` models the exclusive cursor in `follow_sequence`, publication order in `follow_page`, and page budget reduction after a read fails before publishing. It assumes the reader returns committed, ordered records and the output writer reports failure. Native processes test sparse history, exact reconnect, uncommitted writes, compaction, multi-line payloads, and large-page retry.

`EffectAssessment.lean` models `handler_route`, the sealed cache verdict and the workspace pointer guards. The model assumes the journal and cache services return validated evidence. Native tests exercise the sorted preflight, suffix inspection, typed handler refinement, and a failed cache lookup. `test/effect_assessment_upstream.ts` compares the plan with the pinned JavaScript preflight after the engine migrations.

`EffectCrossing.lean` models the atomic admission and terminal writes in `start_attempt` and `settle_attempt`, and the two terminal receipt lookups in `finish_effect`. The model assumes SQLite holds the writer lock and permits rollback across both stores. The native fixture inspects intent while a real process is inside its handler, kills the process, exercises interruption, and injects failures into each commit. `test/effect_crossing_upstream.ts` compares emitted records with the pinned JavaScript producer after the full engine migrations.

`EffectBoundary.lean` models `merge_route` after effect identity normalization and sequence sorting. The model admits exact duplicates and one forward terminal transition. The SQLite fixture covers generated histories, malformed evidence, conflicting results, and suffixes beyond the retained-history and page limits.

`CacheRead.lean` models the provenance priority in `read_cache` and the inclusive age cutoff in `fresh`. The fixtures use the pinned head and ledger layout and exercise stale provenance, corrupt and oversized JSON, and concurrent WAL reads.

`CacheWrite.lean` models immutable provenance arbitration in `write_cache`. It distinguishes a conflicting provenance from a conflicting head and preserves the ledger on a head-only import. Native tests exercise canonical entries, fenced eviction, preservation during a sweep, rollback after a rejected head insertion, and simultaneous writers.

`JournalAppend.lean` models `next_sequence` and the decision order in `write_durable` and `append_in`. It proves monotonic allocation above active and retired floors, fence precedence, and preservation of stored content on retries, conflicts, and failed writes. The model assumes the SQL queries return the correct floors and identity match, the compacted fingerprint identifies the same canonical content, and SQLite provides atomic transactions. The native tests exercise competing writers, retention floors, and rollback after a trigger rejects publication.

`JournalCheckpoint.lean` models the ordered lease, committed-event and compaction checks in `save_checkpoint` and `write_checkpoint_in`. It proves that a fenced writer may save a checkpoint above the retained floor and that a failed write preserves the prior state. Native tests cover replacement, a rejected replacement, and refusal of a checkpoint on the compaction boundary.

`JournalMaintenance.lean` models threshold and tail selection in `maintenance_target` and atomic publication in `checkpoint_and_compact`. The model assumes SQLite gives the maintenance mutation one transaction after the original append commits. The native fixture exercises stale capture, duplicate receipts, and a failed compaction that preserves the original append.

`JournalCompaction.lean` models the event partition in `compact_in`, atomic publication in `compact_run`, and the exclusive cursor cutoff in `check_reader_floor`. It proves that the checkpoint event stays readable, retired sequences retain their retry identity, and a failed commit preserves both event and receipt state. The model assumes SQLite's writer serialization and transaction atomicity, the stored sequence ordering, and correct fingerprint computation. Native tests compare every retired fingerprint against a Python implementation and exercise concurrent compaction, open WAL snapshots, and rollback after deletion or floor publication fails.

`KeyIdentity.lean` models the choice of the last occurrence in each equal-name group in `write_value`, value-slot charging, and the UTF-16 length frame in `frame`. It assumes the object fields are grouped in ascending key and source order before emission and that the native UTF-8 and UTF-16 conversions preserve valid text. Native fixtures use an independent serializer and digest implementation. `test/keys_upstream.ts` checks the pinned canonicalizer and Effect digest layer, including generated finite binary64 values and both idempotency forms.

`RetryPolicy.lean` models the delay ceiling in `ceiling`, provider-hint selection and give-up order in `decide`. The arithmetic model uses natural milliseconds and assumes admitted, nonnegative inputs. Fuzzing and the pinned JavaScript fixture exercise fractional jitter and binary64 backoff, including zero-delay retries and overlapping refusal reasons.

`FlowRound.lean` models ordinal admission in `advance` and the strict budget check in `next`. It proves that an admitted handoff increments once within the safe ordinal range and stays below a supplied budget. The native fixture compares ID bytes against an independent serializer and digest and verifies that competing processes reopening the same handoff produce one persisted successor.

`WorkflowReplay.lean` models the dispatch decision in `route_attempt` and the ownership rebind in `adopt_attempt`. It also proves that cancellation restores only missing, successful action values without an error and stays within the output budget when each restored value fits. It assumes SQLite enforces transaction isolation and verifies the start receipt. The native fixture kills a worker mid-action and starts a replacement with only the run ID, host ID, and liveness evidence. It checks adoption without another start event, replay of terminal results, refusal to repeat an uncertain non-repeatable action, dependency ordering, and cancellation.

`WorkflowRetry.lean` checks the integer-millisecond schedule in `retry_window`, wake classification in `await_retry`, and expiration admission in `start_attempt`. The fixture kills a worker during backoff, then checks that the replacement keeps the original schedule and the retry expires if the replacement starts too late. A separate SQLite lock fixture checks that a blocked admission cannot use a timestamp sampled before acquiring its write lock.

`WorkflowLease.lean` checks `pulse_budget` and the settlement gate in `invoke_with_lease`. The normal process timeout fits within the remaining tolerance, while expiry reserves one bounded reconfirmation. The model assumes a monotonic clock and a joined pulse task that reports its exit. The native process test checks mirrored renewal while a handler is blocked, recovery after a busy write, and refusal to settle after an owner change.

`WorkflowStream.lean` models the coordinator gate in `stream_gate` and the ticket, handler, and result accounting across the bounded channels. The native fixture verifies that a downstream action can release an unrelated handler still in flight, and that a coordinator failure joins a long-running handler before releasing ownership.

`WorkflowParallel.lean` models which steps can execute concurrently, the pre-launch guards in `dispatch_parallel`, and the aggregate output check in `drive`. It assumes the ordinary attempt store enforces its ownership fence. Native tests hold two handlers at a rendezvous, enforce the agent subset cap, kill and recover both active attempts, and cancel a running batch.

`WorkflowLocalRecovery.lean` models the probe guard in `may_probe_local`, the OS absence witness in `local_evidence`, and the subsequent exact-tuple claim. It assumes a host ID identifies one PID namespace and the injected process service reports the kernel's result. The native fixture hard-kills owners, recovers one replay-safe attempt under its existing identity, and verifies that a recorded irreversible intent prevents another call.

`WorkflowChildIdentity.lean` models the child identity tuple and stable replay for equivalent payload encodings. It assumes deterministic canonical encoding and digest services. The native fixture checks the pinned child ID vector and parent relation. The upstream fixture compares identifiers with the pinned Smithers interpreter's `childExecutionId` function and completes a suspended native child through the pinned JavaScript deferred store.

`WorkflowChildWait.lean` models receipt priority in `await_child`, the atomic admission and lease release, and the first cancellation request preserved by `cancel_open_children`. It assumes SQLite serializes writers and rolls back changes across its tables. The native fixture injects write failures, kills the resumed parent, and checks independent workers, child failure and cancellation, and both missing and retained evidence. The settlement fuzzer independently checks the parent's result byte budget with seed 78947.

`WorkflowReference.lean` models own-property selection and the reference admission checks in `prepare_reference` and `resolve_action_input`. Native tests exercise serial, parallel-batch, and streaming dispatch, including a parked replay and a missing reference. Seed 79537 distinguishes absent, null, own, and inherited properties. The pinned fixture compares 72 projections with Smithers JS.

`WorkflowCatch.lean` models the cause scan in `catch_input`, the tag filter, and passing the first typed failure to the recovery workflow. It assumes that a retained child result was committed under the matching plan and owner. The native fixture covers selection, recovery across a durable wait, and cancellation through the active arm. Seed 79063 checks which mixed causes admit recovery and which error becomes the payload. `test/workflow_catch_upstream.ts` compares 24 normal, recovered, and unhandled outcomes with the pinned interpreter.

`PersistedPlan.lean` models the earlier-node constraint, the redundant row identity comparison in `read_plan_node`, and the two approval digest checks in `verify`. It assumes the injected digest returns the key for the canonical input and SQLite supplies the selected snapshot. Native tests hold an append uncommitted, forge a derived edge, and corrupt redundant SQL columns. Seed 79229 checks material preimages, and `test/persisted_plan_upstream.ts` reads 32 plans written and appended by the pinned Smithers JS compiler and store.

`UnicodeNormalization.lean` models progress in the generated table lookup and the combining-class blocker in `nfc`. The native conformance fixture checks all published Unicode 17 NFC rows and the default uppercase mappings. Seed 79501 exercises idempotence over mixed marks, Hangul, and case expansions. The plan fixture compares normalized names and file-effect keys with the pinned Smithers compiler. [Unicode Normalization Forms](https://www.unicode.org/reports/tr15/)

`PlanStructuredEffects.lean` models conservative glob inclusion, tree-root boundaries, and progress through recursive wildcards. The native fixture checks filegroup expansion, exclusions in static overlap, tree ancestry, and invalid declarations. Seed 79411 compares the matcher with an independent recursive oracle, and the pinned interpreter comparison includes literal and structured plans.

`PlanLiteralEffects.lean` models alias folding, conflict strategy precedence, the reverse-path check before inferring an ordering edge, and preservation of older annotations across generations. Seed 79379 checks the native path fold and rejects inaccessible workspace aliases. Native and pinned JavaScript fixtures cover write conflicts, reader dependency inference, explicit sequencing, removals, and append-only annotations.

`WorkflowNativeRewind.lean` models preservation of the native workflow identity and key origins, clearing its settlement, and the irreversible-attempt cutoff in `require_native_rewind_effects`. Seed 80311 exercises the native state rewrite. The native fixture kills a worker after a later action starts, rewinds to an earlier completed attempt, releases the recorded owner, and resumes the saved workflow. It verifies preservation of retained effects and refusal across an irreversible attempt.

`TimeTravelIdleRewind.lean` models the journal head comparison in `native_rewind_matches`, atomic archive and audit publication in `rewind_idle_workflow`, and retry validation in `prior_native_rewind`. SQLite supplies the write lock and transaction rollback. Seed 80347 exercises head and generation bounds. The native fixture injects ignored generation and receipt writes, races matching and distinct audit IDs, checks old-generation bytes, resumes through the worker, and rejects a receipt whose archive evidence was removed.

`ArtifactStore.lean` models the read bound, digest check, mutation claim, and descriptor identity cleanup in the filesystem adapter. It assumes atomic filesystem links and rename, stable writes, and the pinned Smithers lease protocol for peers. Seed 80431 checks signed file bounds and binary payloads. Native tests cover concurrent puts, partial-write refusal, corruption and healing, and symlink and FIFO confinement. The pinned Smithers fixture reads and publishes 24 blobs in the shared layout and holds a real JS lease over a competing Blood put.

`ModelFraming.lean` models the raw byte and record counters in `charge_chunk`, CRLF normalization, emission after chunk admission, and the SSE completion sentinel. Seed 80513 varies chunk boundaries around complete events and UTF-8 code points. Native tests cover live delivery, cutoff, malformed UTF-8, and typed failures. The pinned Smithers and Effect stream fixture compares 136 framing cases.

`ModelTranscript.lean` models the first-settlement rule, retry reset, partial usage updates, type-consistent deltas, and preservation of incomplete argument text. Seed 80587 exercises retry histories and settlement conflicts. The native CLI checks bounded admission, and the pinned Effect fixture compares 98 message folds and seven invalid events.

`ModelToolStream.lean` models finite-object admission in `ToolStream.end`, preservation through `ToolStream.interrupt`, and the truncation policy in `settle_anthropic`. Seed 80641 exercises fragmented tools and malformed, empty, and non-finite inputs. Native tests pipe Anthropic events through `model transcript`. The pinned Effect fixture compares 103 provider streams. The [HTTP error cases](test/model_anthropic_faults.json) are shared between the Effect comparison and the local TLS test.

`AgentCell.lean` models settlement admission, complete fences, ordered deduplication, and the joined source byte bound. Seed 80731 exercises repeated blocks and incomplete replies. The pinned Smithers fence fixture compares 64 projections after adapting the language marker and separator. Code Mode tests exercise admission, replay, and source divergence through the host transport, and the Linux gVisor fixture compiles the projected Blood cell and verifies its journaled tool calls.

`AgentFrame.lean` models the first valid proposal, the closed-frame dispatch guard, replay of the exact refusal, and publication after a successful sandbox exit. Seed 80819 checks typed proposal and replay evidence. The native fixture recovers after a guest failure with a recorded proposal, tests complete, park, and continue, and verifies that late calls retain their refusals across replay. The Linux gVisor fixture runs a Blood cell using the guest context API and checks the resulting transition and durable replies.

`AgentSession.lean` models request pinning, the frame budget, and atomic publication when the tool link has finished. It assumes SQLite supplies atomic transactions and compares the exact recorded link identity. Seed 80891 checks phase selection and cursor admission. The native fixture injects a failure between the receipt write and cursor update, then retries the same frame and verifies its tool receipts. It also checks competing writers, stale frames, closed sessions, and replayed receipts. The gVisor fixture drives a session across two compiled model cells and checks its durable cursor.

`AgentSessionWake.lean` models an exact park generation and reason, unique event receipts, and atomic reopening without advancing the cursor. Seed 80929 exercises the admission conditions. The native fixture tests rollback between writing a wake receipt and reopening, competing events, and stale wake replay after a later park and after completion. The gVisor fixture checks a real parked cell, an operator wake, and a subsequent completing cell.

`AnthropicRequest.lean` models budget precedence, cache selection inside the retained prefix, dropped transcript blocks, and native tool deferral. The budget proof assumes finite integral tokens and exact addition. Seed 81013 exercises budget admission and generates differential requests through the pinned Smithers Effect protocol. The native fixture covers request size, tool output isolation, Unicode signatures, and deterministic replay.

`AnthropicHttp.lean` models the outer curl quoting, the cumulative header budget, and equivalent collection from identical normalized events. Seeds 81101, 81137, and 81163 exercise arbitrary header splits, stdin option lines, and agreement between streamed and in-process folding. The native test uses system curl with a temporary loopback TLS peer to check credential isolation, fragmented SSE, early termination, and classified failures.

`AgentModelAttempt.lean` models sequential issuance, lease expiry, settlement by the current attempt, and the exact source gate before the sandbox. It assumes comparable epoch times, digest identity, and atomic SQLite commits. Seed 81241 exercises attempt admission at the lease boundary. The native fixture covers failed observation writes, late answers, and exact replay without another provider request. The gVisor fixture compiles a model-authored cell from a recorded provider response.

`AgentSessionDrive.lean` models in-frame correction, frame advancement, parked wake admission, and the retained prompt budget. The retry model also checks the eight-attempt boundary and distinguishes the final recorded error from an expired issue. Seed 81307 checks Unicode clipping at byte boundaries. The native fixture drives correction, continuation, park, wake, and completion from one request, and it verifies restart without repeating a provider call. The gVisor fixture drives and replays a session through the installed command.

`CodeModeValidation.lean` models compiler-only exit and handshake evidence. Seed 81341 checks the pairing of exit, protocol line, and tool activity. The native fixture refuses an unexpected program handshake or output. The gVisor fixture compiles the same cell through validation and ordinary execution to check that validation never launches it.

`AgentModelCompilation.lean` models retention of the first compiler receipt, matching source digests, and in-frame correction after a confirmed compiler rejection. Seed 81397 exercises the correction gate. The native fixture aborts the receipt write and verifies that execution stays behind the gate. The gVisor fixture re-asks after a real compiler error and replays the repaired cell from the journal.

`HarnessDetection.lean` models absolute binary precedence, credential read admission, probe environment allowlists, UTF-16 display bounds, bounded capture through successful exit, and model ID admission. Seed 81431 exercises version ordering and sanitization and generates 144 comparisons with the pinned Smithers detector and RPC schema. Seed 81503 exercises model order, provider filtering, deduplication, and credential containment. The native fixture checks parallel execution, timeout and reaping, oversized output, account metadata, and all three OpenCode listing modes using local test executables.

`IntegrationContract.lean` models documentation rewrapping, signal segment admission, retry authorization, and safe provider message IDs. Seeds 81559, 81571, and 81589 cover Unicode whitespace, canonical signal round trips, and retry disposition. The integration fixture runs the projected failure through the retry CLI. The differential fixture compares 342 records with the pinned Smithers and Effect implementations.

`JujutsuRepository.lean` models revision admission, operation-pinned snapshots, lock publication and release, and same-host process reclamation. Seed 81631 covers identifier syntax, version admission, and lock owner parsing. The native fixture uses actual Jujutsu workspaces to test capture, restore, shared lock contention, and recovery. The differential fixture compares 18 snapshots against the pinned Node adapter.

`SnapshotProjection.lean` models lineage isolation, carried and replaced pointers, inclusive frame cutoffs, atomic publication, and fork evidence fencing. Seed 81689 checks the lineage fold against a separate state model. Seed 81709 varies every field of the prepared fork evidence. The differential fixture compares 432 journal rows with pinned Smithers. The end-to-end fixtures cover capture and restore, projection resumption, concurrent refresh, rollback, and a frame anchor change while a provisional fork workspace opens.

`WorkflowNativeFork.lean` models the preference for a child’s own attempts in `bind_attempt`, the inherited-key search, and the restartable native state in `fork_workflow_state`. It assumes the injected attempt store returns receipts from the fork's own run. Seed 80261 exercises key-origin validation. The native fixture runs a serial fork with an edited result, a fork of that fork, and a parallel fork, and checks action observations and original attempt rows.

`WorkflowStateHistory.lean` models how native state decisions preserve the payload or explicitly record unavailable state, and how the run and decision publish together. Seed 80231 checks the native publication and redaction case. Native tests cover idempotent admission, child history, and rollback after journal insert failures during creation and settlement. The pinned Smithers store reads native run and child state decisions from the shared journal.

`TimeTravelRecoveryPlan.lean` models generation-aware evidence in `recovery_committed`, the advanced-run guard in `recovery_route`, and the terminal settlement predicate. The native codec is generated from the pinned Effect `AuditDetail` schema by `verify/schema/generate_recovery_detail.ts`. Seed 80203 covers 109 generated and fixed recovery cases. The native fixture verifies terminal settlement and protects runs with remaining external work. The pinned Effect recovery layer settles four equivalent terminal audits and produces the same stored dispositions.

`TimeTravelArchive.lean` models the root and child owner checks, the strict suffix cutoff, archive generation identity, and the attempt and transaction guards. SQLite supplies serialized writes and exact statement row counts. Seed 80161 exercises archive count bounds and 20 independent suffix folds. Native tests cover incorrect owners, ignored inserts and deletes, a late receipt failure, causal wait projections, attached child history, and two generations. The pinned SQL store fixture compares two rewind commits and the resulting archives and projections.

`TimeTravelRewindAudit.lean` models the single active quarantine in `claim_audit_wait`, the token-scoped restoration in `end_audit_wait`, and joint publication of the audit and the run. Native claim and takeover paths check the quarantine while holding SQLite's writer lock. Seed 80111 checks the audit patch and 24 saved wait combinations. The native fixture races audit openers, exercises activation after a JS quarantine, and injects failures in both wait capture and restoration. The pinned JS store opens and settles audit and receipt rows across both runtimes.

`TimeTravelForkWorkspace.lean` models name and hash bounds, the ownership check in `forget_jj_lane`, the ordering in `provision_fork`, and the cleanup acknowledgment fence. It assumes the configured workspace directory is private and the injected Jujutsu executable follows its command contract. Seed 80089 exercises workspace-name boundaries, including UTF-16 and path separators. The native fixture uses Jujutsu 0.39.0 to check a hidden commit, a refused database write, a hard-killed coordinator, and protection of an unrelated workspace directory.

`TimeTravelCarriedFork.lean` models the spawn cutoff, the causal boundary in `child_cut`, the new parent and original key origin in `fork_source_state`, and atomic publication with the root. Seed 80063 checks the child cut against generated inbound and edit sequences. Native tests cover duplicate and unowned destinations, a failed child after an earlier child was staged, an inbound event at genesis, and isolated attempt receipts. The pinned Effect fixture compares an unedited and an edited carry, including copied state, attempts, marker records, and snapshot anchors.

`TimeTravelRootFork.lean` models exact frame admission, the finished-receipt selection in `stage_finished_attempts`, the crossing guard in `require_resolved_crossings`, the restartable state projection, and the atomic publication in `create_root_fork`. It assumes SQLite serializes writers and rolls back the full transaction on failure. Seed 80021 exercises restartable state and independent prefix checks. Native tests cover live ancestry, compacted history, marker rollback, cleanup fencing, six concurrent writers, and fork-of-fork marker coordinates. The pinned Effect fixture compares eight publications, including copied journal and attempt rows.

`TimeTravelStateHistory.lean` models the inclusive ordered fold in `prefix_state` and the immutable fields merged by `restore_fork_origins`. It assumes the SQLite source provides one ordered journal row per sequence and the generated codec projects the declared v1 fields. Seed 79973 checks immutable origins and 72 queries against a separate prefix fold. The pinned Effect fixture compares 75 queries, including nested state projection and legacy forks.

`TimeTravelForkIntents.lean` models serialized ID reservations in `mint_in`, stamp advancement in `abandon_at`, and acknowledgment fencing in `forget_at`. Seed 79939 exercises ID boundaries. Native tests cover 16 concurrent reservations, equal-cutoff expiry, a clock behind a claim stamp, stale acknowledgments, and rollback at the maximum stamp. The pinned store fixture reserves and acknowledges intents across both runtimes.

`TimeTravelFrameHistory.lean` models the prefix visibility and attempt identities in `attempt_refs` and the optional generation predicate in `archive_has`. The proof assumes the SQLite query provides sequence order. Seed 79901 covers safe archive coordinates and 64 generated prefix queries against a separate Python fold. The pinned JavaScript fixture compares another 48 attempt and archive queries over native and migrated state.

`WorkflowSpawnLineage.lean` models the identity written by `spawn_body` and the atomic admission in `await_child` and `create_race`. Seed 79873 checks that the payload keeps the original parent and child IDs and reports an independent child. The native fixture forces a journal failure after staging the child and its receipt, then verifies retry and exactly one event per child. The pinned time-travel store reads a lineage event published by a native child admission.

`TimeTravelLineage.lean` models the root-only cutoff in `edge_crosses`, the attached frontier in `include_edge`, and the provenance filters in `edge_query`. It assumes the lineage indexes installed by migration 5007 and a stable SQLite read snapshot. Seed 79841 exercises the cutoff and origin exclusion. The native fixture covers duplicates, cycles, copied handoffs, and forged parent claims, then compares 48 generated queries with a separate walk. The pinned SQL store fixture compares 24 lineage queries.

`TimeTravelSnapshots.lean` models the inclusive frame filter and per-lineage maximum in `at_frame` and `latest_per_lineage`, tuple replacement in `record_in`, and the legacy archive generation in migration 5002. It assumes SQLite orders the selected coordinates and publishes transactions atomically. Seed 79801 exercises frame validation. Native tests cover concurrent snapshots, uncommitted writes, batch rollback, and an archive upgrade. The pinned JS fixture compares the full upgraded schema and 51 queries through the Blood and Effect stores.

`WorkflowActionContract.lean` models the version, schema digest, and replayability checks in `contract_matches` and the legacy key projection in `prepare_at_depth`. Seed 79781 exercises contract mismatches. The native fixture checks that rejected contracts create neither runs nor attempts, and that a matching action replays one recorded attempt. The pinned fixture adds 16 authored action plans and compares their outputs with the same version registered in Smithers JS.

`PersistedPlanWorkflow.lean` models effect and authority admission in `pure_step`, slot ordering in `read_slot`, and the connected-plan check in `workflow_projection`. It assumes the verified plan's topological order and the pinned graph compiler's literal and reference encoding. The native fixture starts a workflow from a verified plan recovered from SQLite and tests forged keys, unsupported actions, disconnected nodes, and ambiguous slots. Seed 79739 exercises slot ordering. The pinned fixture builds and compiles 24 authored graphs, then compares Blood's results with the JS interpreter.

`WorkflowValue.lean` models the output budget and channel selection in `dispatch_value` and the attempt boundary in `dispatch_one`. Seed 79711 checks the JSON frame against an independent byte count. Native tests cover replay and recovery of typed null. The pinned interpreter fixture compares 48 `Node.succeed` and `Node.fail` outcomes.

`BoundChildPayload.lean` models payload-only destination checks in `binding_destination` and the resolved identity in `await_bound_child`. It assumes a deterministic digest service, a stable compiled action catalog, and the same committed predecessor outputs on replay. The native child fixture verifies restart, the one attached child row, and refusal before child admission when a destination or source is invalid. Seed 79667 covers destination paths. The pinned JS fixture checks 16 computed child IDs and their returned payloads.

`WorkflowInputBindings.lean` models the ordered null spans in `locate_bindings` and the byte accounting in `append_input_fragment`. It assumes the layout walks the canonical input in its serialized order. The composition proof shows that a missing source anywhere prevents materialization. When all bound leaves are within a child payload, successful replacement preserves the surrounding envelope bytes. The proof assumes the span layout and does not verify the parser. The native fixture tests invalid destinations, multiple sources, oversized expansions, serial and parallel replay, and missing results before attempt admission. Seed 79631 exercises splice positions and intact string literals. The pinned interpreter fixture compares 24 nested payloads, including an own `__proto__` property and a reference that resolves to null.

`EngineMigrations.lean` models the recorded-name boundary, package ownership and cursor rules in `route` and `pending`, atomic publication in `run`, and sequence reservation in `append_legacy_fact`. It assumes SQLite serializes writers and commits or rolls back the schema, journal, and ledger together. The native fixture covers eight concurrent installers, normal workflow and plan calls, an older schema, and a failed last receipt after staged schema and backfill writes. Seed 79601 exercises the package cursor rules. `test/engine_migrations_upstream.ts` compares the complete SQLite schema, ledger, copied leases, and journal bytes on fresh and populated databases with the pinned Smithers migrator.

`PersistedPlanDiff.lean` models exact reservations, same-key FIFO selection, and same-ID fallback in `pair_ordinals`. It assumes unique IDs and one ordered group per earlier key. It also models the upstream-ID comparison in `attribution`. The native fixture covers duplicate keys, exchanged IDs, approval-only changes, and tampered plans. Seed 79571 compares pairing against an independent scan, and the pinned JavaScript fixture compares 33 reports.

`PersistedPlanCompile.lean` models the visit marks, bounded traversal work, and prefix preservation in `draft_order` and `compile_nodes`. The native fixture covers stable dependency order, cycles, duplicate and missing references, and verification of compiled output. Seed 79309 exercises draft graph shapes. The pinned JavaScript fixture compares 32 native compilations and elaborations with the upstream plan compiler.

`PersistedPlanWrite.lean` models the prior-envelope match in `prefix_matches` and `advance_plan`, first-writer admission, and atomic publication in `append_plan`. It assumes SQLite serializes writers and rolls back the entire update. The native fixture races record and append processes and aborts an edge insert after the envelope update. Seed 79253 varies every envelope condition. The pinned JavaScript store reads Blood writes and appends a generation that Blood then verifies.

`WorkflowRace.lean` models the first decisive prefix in the native race service, the quorum impossibility bound, and the atomic publication in `persist_race`. It assumes that each terminal child transition publishes its own revision under SQLite's writer lock. Seed 79141 checks varied settlement prefixes for all three modes. The native fixture verifies revision order, cancellation rollback, replay after deleting the winning child, and missing evidence. `test/workflow_race_upstream.ts` compares 21 verdicts across the three modes with the pinned interpreter.

`WorkflowSubmission.lean` models first admission, identical resubmission, conflicts in plan, parent, or payload identity, and preservation of the payload through settlement. It assumes the SQLite create transaction serializes writers. Native tests race submitters, then drive the saved graph from a separate process and read back its result. Seed 79001 checks equivalent JSON representations and distinguishes JSON null from missing payload. The pinned Smithers JS RunStore reads the pending Blood submission after its engine migrations.

`WorkflowWatch.lean` models the page cadence in `watch_tick` and the bounded delay and timestamp in `watch_delay` and `next_retry_ns`. It models how `ensure_released` finds the first cleanup failure after the command publishes its page. The native fixture holds a real SQLite lock over a polling pass, releases it, then verifies automatic signal and timer dispatch across pages.

`WorkflowWake.lean` models candidate classification in `wake_reason` and progression by the last scanned key in `ready_in`. It assumes the SQL page is strictly ordered after its supplied cursor. The native test pages through an unready row, drives pending admissions and ready waits, races two drain processes, and confirms that one plan error does not stop other candidates.

`WorkflowTimer.lean` models the original-deadline rule in `await_timer`, the transactional clock completion and consumption in `fire_clock`, and closure without a wake in `close_run_timer`. It assumes a serialized and atomic SQLite writer. The native tests verify fractional deadlines, independent timers on identical payloads, and rollback on errors at both scheduling and firing. The pinned JavaScript clock fold reproduces the native deadline, completion, and consumption facts.

`WorkflowWait.lean` models the fence and cancellation decisions in `wait_route` and the park, replay, and lease updates in `await_event`. It assumes serialized SQLite writers and atomic commit. The native tests restart an execution across two waits, race a signal with a fresh driver, replay a recorded interruption, and recover from an injected failure to journal consumption.

`WorkflowCancellation.lean` models plan identity on both drive paths, recovery against an unchanged heartbeat and preservation of the first request through ownership transfer. It assumes correctly decoded rows and a trusted local process probe. It also models the cancellation guard in `settle_attempt`, the first receipt in `write_acknowledgement`, and publication in `transition_run`. It assumes SQLite serializes writers and rolls back the whole transaction. Native tests cancel an active compiled handler, read its acknowledgement, and race a committed request against a blocked settlement writer.

`DeferredDelivery.lean` models the exact event and token guard in `can_deliver` and the first-writer transaction in `deliver`. It assumes SQLite's serialized writers and atomic commit. The native fixture races separate signal processes, injects a failed journal insert, and checks that the journal has digests while the value remains in the completion row. `test/deferred_upstream.ts` verifies both directions using the pinned JavaScript store after its full engine migrations.

`ControlCancelWrite.lean` models the first-writer rule in `cancel_in` and the atomic request and journal fact in `request_control_cancel`. It assumes SQLite serializes writers and rolls back both writes together. The native fixture races distinct operators, aborts the journal insert to verify rollback, and drives an attributed cancellation to settlement.

`ControlCancellation.lean` models the nonincreasing causal cutoff and source precedence in `attribute_cancel`. The native fixtures cover ancestor chains, cycles, repeated requests, malformed evidence, cancellation at epoch zero, and schemas without a journal. The differential fixture projects the same generated ancestry and durable records with the pinned JavaScript implementation.

`ControlWaits.lean` models lineage precedence in `origin_of`, attachment and depth bounds in the wait query, and approval precedence in `read_run_summary`. The SQLite fixture covers shared and cyclic ancestry, detached and continuation edges, exact wait tokens, and legacy rows.

`ControlStatus.lean` models progress cursor updates in `status_from_entries` and the pinned monitor fallback in `monitor_health`. The native fixture reads the normal journal path and covers foreign incarnations, malformed observations, stale progress, and a compacted cursor.

`ControlHealth.lean` models evidence ordering in `newer_probe`, the authority and validity window in `is_fresh`, and when `rollup` may derive activity. `test/control_health_upstream.ts` compares Control output with the pinned JavaScript projection on generated evidence.

`CodeModeAuthorization.lean` models approval parking, committed replay, the read budget, and receipt binding to a call and policy. The native fixture changes policy during an active process, retries a parked slot under a new policy, and checks that a replay returns the stored status.

`CodeModeSystem.lean` checks the epoch conversion boundary, the 53-bit sampling grid, and reuse of a committed observation. Native tests race several workers on one link and compare all replies with the SQLite ledger. The gVisor fixture compiles a cell that reads time and entropy through the host and verifies that a direct clock request fails to compile in that mode.

`CodeModeJournal.lean` models the prefix decisions in `route_call`, exact request matching in `read_call`, and the write and completion rules in `settle_call` and `finish_link`. It assumes stable digests and serialized SQLite writers. Native tests kill and replace a process after the first persisted reply, force a reply insert to fail, and exercise concurrent replay, plan changes, malformed evidence, and a closed link.

`CodeModeTools.lean` models the first-line gate in `process_guest_line`, exact-name grants in `is_allowed`, and the deadline and ordinal checks in `tool_slot`. It assumes the trusted image emits the startup line and the tool implementation honors the remaining deadline. Transport tests exercise split frames, denied tools, malformed UTF-8 and JSON, budget exhaustion, and compiler output. The Linux fixture uses three sequential tool replies from a compiled Blood program.

`CodeModeBounds.lean` models `room_for` and `remaining` in the Code Mode transport. The host fixture checks the full container argv, unavailable isolation, the output boundary, watchdog acknowledgment, failed cleanup, and removal after a client dies. The Linux gVisor fixture compiles and runs real Blood programs and checks the applied container policy, compilation and runtime failures, output overflow, termination, and cleanup after client death.

The workflow sanitizer test on Blood 0.0.30 retains three suppressions for allocation sites first observed on 0.0.19 in the scheduler and Linux telemetry. The scheduler sites also appeared with LeakSanitizer explicitly enabled on macOS. Smithers allocation checks stay enabled. Remove the suppressions when the pinned runtime passes the check without them. [Original LeakSanitizer report](https://github.com/smithersai/smithers-blood/actions/runs/51499644700)

`test/run_create_upstream.ts` applies the complete pinned JavaScript engine-store migration set to a temporary database. It verifies creation, cancellation, claim and activation, ownership takeover and recovery, step attempt persistence, checkpoint publication, and journal retries across compaction by both writers. It also covers lease renewal and acknowledgement over a JavaScript-owned run and replay from a checkpoint. Run this from a checkout of Smithers `22e35152` with its pinned dependencies installed.

```sh
bun /path/to/smithers-blood/test/run_create_upstream.ts /path/to/smithers-blood/dist/smithers-blood
bun /path/to/smithers-blood/test/keys_upstream.ts /path/to/smithers-blood/dist/smithers-blood
bun /path/to/smithers-blood/test/retry_upstream.ts /path/to/smithers-blood/dist/smithers-blood
```

For journal and rewind queries, read the recorded `lineageId` from event metadata. The native and TypeScript producers can assign different default labels to the same root. Both readers accept the stored identity. The interoperability fixture checks the creation and completion snapshots and both attempts against a live TypeScript reader.

## Switching from Smithers JS

Before considering a switch, the Blood CLI needs to run the same workflows against representative Smithers projects, with compatible outputs, durable state, interruption, retries, and recovery. The compiled Blood action runner now executes and resumes dependency graphs, with the build-summary workflow as an end-to-end fixture. Full workflow semantics, Remote Control, in-process journal subscriptions and projections, and the full agent catalog remain open. Linux and macOS verification, a reversible migration rehearsal, and an independent Fable review of the release candidate are part of that decision. The workspace pins the pre-alpha Blood 0.0.30 toolchain. Live authenticated transports will need a production-approved TLS implementation. [Blood release notes](https://github.com/anomalyco/blood/releases/tag/v0.0.30)
