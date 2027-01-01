# Bloody Smithers package coverage

The [package reference](examples/package-guide/README.md) compares a local build with the [Smithers workspace at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers). All 29 workflow and 17 agent workspaces have Blood counterparts. Use the reference to inspect actual public signatures, dependencies, tests and upstream export paths. The table below lists verified behavior and remaining gaps.

## Current additions

The [CI host guide](packages/ci/README.md) follows one revision from the API to private Git and SQLite. The two-layer factory comparisons use [Smithers ab9230be](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci).

| Package | Exercised here | Remaining boundary |
| --- | --- | --- |
| [Branching flows](packages/flows/README.md#choose-between-two-paths) | Select an inline arm with a typed value, join its output and resume across SQLite restarts | Canonical JSON equality and replayable handlers. Dynamic predicates and independent child dispatch are outside this helper. |
| [Resident frames](packages/ci/chain/FRAMES.md) | Rolling spine identity and content-checked pending rows on an owned line | Optional frame protocol. Durable checkpoints and the legacy API retain their identities. |
| [Workspace checks](packages/ci/WORKSPACE.md) | Blood file and package planners, shared input invalidation and a literal glob matcher | Advisory only. Supply the full manifest graph and both sides of a rename. |
| [Line signing](packages/ci/chain/SIGNING.md) | Persist public issuer IDs across checkpoints, intersect them with host keys and check resumed measurements | Verifier material stays with the trusted host. Summary-only replay is refused. |
| [Local store compatibility](packages/ci/local/README.md) | Migrates unstamped factory stores and checks schema versions on open and in transactions | Refuses newer databases before writer access. Incomplete SQLite copies require recovery. |
| [Replay diagnostics](packages/ci/REPLAY.md) | Step output, printed failures, replay history and no-progress explanations | Pure Blood projections plus a bounded, offline CLI. Inputs and results remain local. |
| [CI lifecycle](packages/ci/chain/LIFECYCLE.md) | Four independent Stage 7 tables and a deterministic event scheduler | 356 model observations, six mutations, CLI selections and trace witnesses. |
| [CI replay timing](packages/ci/report/TIMING.md) | Project observed and comparable timings separately, check coverage and counts on every commit, and recompute cache reuse advice | Evaluates v1 reports. Does not run jobs, disable checks or change CI settings |
| [Signed CI hosts](packages/ci/execution/host/SIGNING.md) | Apply the configured issuer policy at measurement, replay, projection and audit. Test a real file comparison across process restarts | Stage 7. Trusted host code supplies keys, allowed issuers and engine isolation. The stock CLI uses the legacy policy |
| [OpenCode parent and merge](packages/ci/report/PAIR.md) | Plan and run matching batches on clean checkouts or convert colorless Bun logs to bounded receipts, match repeated failures within batches and export a self-contained red comparison page | The caller supplies isolated, trusted checkouts or previously recorded logs. No promotion or causal inference |
| [CI execution evidence](packages/ci/adapters/README.md) | Reconcile individual attempts, cache use and process outcomes. Isolate cold runs and read versioned receipts | Stage 7. The host must supply the engine and authenticate the measurements |
| [CI evaluation profiles](packages/ci/chain/EVALUATION.md) | Check Stage 7 snapshot bindings, simulation policy, all 14 floors, TAP and Vitest verdicts | Offline evaluation only. External execution evidence and verified provenance are still required for release |
| [CI proof admission](packages/ci/chain/SIGNING.md) | Sign, verify and replay v4 proofs against an explicitly supplied issuer policy. Recompute content IDs before admission | Stage 7 compatibility with stricter handling of unconfigured signers. Provisioning, transport and release authorization remain external |
| [flow](packages/flow), [patterns](packages/patterns) | Nested calls, branches, timers, approvals, race, quorum, compensating sagas, discovered check suites, escalation and [two-round delegation](packages/patterns/README.md) | Full schema parity, arbitrary nested actions in delegation and durable compensation for irreversible actions |
| [flows](packages/flows) | Typed declarations, plan preflight, opt-in local and durable retry policies, bounded Bun batches and an optional SQLite host for start, ensure, submit, wait, signal, observe, resume, [same-host crash recovery](packages/flows/README.md#recover-a-worker-that-exited-mid-action) and five typed human question kinds | Local execution defaults to one attempt. Local retries keep no state across restarts. SQLite supports registered, top-level replayable workflows and requires an explicit lease helper |
| [core](packages/core) | Skill and Markdown lowering, permission ceilings, model gates, [durable SQLite dispatch](packages/core/sqlite) and restart | General discovery, provider adapters and remote enforcement |
| [kernel](packages/kernel/GRANTS.md), [capability](packages/capability) | Monotone permission ceilings, scoped grants in memory or via [kernel-sqlite](packages/kernel-sqlite), request handling and typed journal replay | Asynchronous replies and dispatch integration |
| [crypto](packages/crypto) | Native and injected SHA-256, prefix reuse and name-based UUIDs | JavaScript closure identities and browser backend |
| [ci.execution](packages/ci/execution) | [Derive](packages/ci/execution/host/DERIVE.md), [verify](packages/ci/execution/VERIFY.md), [plugin](packages/ci/execution/PLUGINS.md), [cache](packages/ci/execution/host/CACHE.md) and [repair](packages/ci/execution/host/REPAIR.md) flows over a durable line | Multi-host scheduling and production authority |
| [ci.execution.runner](packages/ci/execution/runner), [explicit](packages/ci/execution/explicit) | Private checkout, lookup journal, non-promoting audit, [approved native comparison host](packages/ci/execution/explicit/HOST.md) and [executable fixture](examples/ci/comparison/README.md) | Larger target graphs, isolated project execution and a trusted proof issuer |
| [ci.execution.refs](packages/ci/execution/refs) | Lease and generation fencing, first-parent replay, atomic private ref writes and interrupted publication recovery | Renewal scheduling, retention and remote authority |
| [ci.adapters](packages/ci/adapters) | Isolated Git snapshots, first-parent history, patch and blob reads, private materialization, language units, workflow triggers, typed matrices, setup requirements, job dependencies, condition witnesses and per-check blockers, private checkout observations, verified cache producers, isolated counterfactual trees, cold probe replies and trace admission | Live measurement, remote transport, rebase and provider writes |
| [ci.chain](packages/ci/chain) | Obligations, dependency closure, v4 ranking and learning, resumable analysis, input and output provenance, proof-gated heads, rollback, cache triage, replayable fault isolation and fenced replacement receipts | Authenticated runner, remote refs and reorg execution |
| [ci.journal](packages/ci/journal) | State blobs, line and step commits, effects, projections, outbox and recovery | Hosted persistence and multi-tenant access |
| [ci.local](packages/ci/local) | Transactional SQLite line snapshots, replayable events, revision views, [injected local measurement](packages/ci/local/CHECK.md), crash recovery and idempotent settlement | Production execution, reconciliation of uncertain attempts and hosted synchronization |
| [ci.api](packages/ci/api) | MCP, closed schemas, [20 typed client methods and watch](packages/ci/api/CLIENT.md), [HTTP and SSE routing](packages/ci/api/HTTP.md), memory and SQLite hosts | Network service, authentication and production delivery |
| [ci.factory](packages/ci/factory) | Principal-scoped retries, line-scoped IDs, event projection, settings, calibration, queue, budget, cold audits and settlement policy | Authenticated production evidence and hosted queue dispatch |
| [run-store](packages/run-store), [journal](packages/journal), [engine-store](packages/engine-store) | Public store and journal services with shared SQLite implementation | Remote backends and distributed conformance |
| [merge-queue](packages/merge-queue), [sync](packages/sync) | Queue reducer, replay, scheduling, interval validation, UTF-16 edits | Live JJ, RPC and hosted adapters |
| [platform-bun](packages/platform-bun), [platform-node](packages/platform-node/README.md) | Host processes, liveness policies and injected signal checks, file updates, timers, environment | Complete JavaScript host interoperation |
| [platform-browser](packages/platform-browser), [platform-cloudflare](packages/platform-cloudflare), [sandbox](packages/sandbox) | In-memory storage and injected interpreter, worker and container contracts | Vendor integration and live deployment |
| [triggers](packages/triggers/README.md) | Five- and six-field UTC cron, catch-up, overlap, SQLite leases and injected scheduling with process recovery | Other time zones, polling host, channel authentication, cancellation timeouts and production dispatch |
| [chain](packages/chain/README.md) | Deterministic call slots, authorization and approval, recovery, bounded child chains, SQLite journal and typed read-only CI queries through Anomaly Code Mode | Typed programs only, local children, trusted private storage and no general model author or JavaScript evaluator |
| [model-host](packages/model-host/README.md) | Offline provider turns, ordered fallback, stream projection, held tools, fenced SQLite recovery, journal delivery and replay through flows | Live provider bindings, remote callback authentication, transport cancellation and existing TypeScript databases |
| [memory](packages/memory/README.md) | Bank policies, keyword recall, TTL, facts, notes, history, compaction and frozen contexts in dedicated SQLite storage | Existing TypeScript databases, vector search, automatic retention and flow decoration |
| [notifications](packages/notifications/README.md) | Durable admission, coalescing, promotion, boundary replay, typed steering messages and a filtered inbox through the engine journal | Authenticated host routing, outbound alert channels and delivery workers |
| [mcp](packages/mcp/README.md) | Serial JSON-RPC client, negotiated capabilities, cancellation, permission checks and projected CI tools via injected transport | Network and process hosts, concurrent calls, prompts and resources |
| [harness-detect](packages/harness-detect/README.md) | Typed catalog, filtered discovery, display text and explicit selection over the same harness host | Token decoding, direct profile readers and execution are outside the new package |
| [fs](packages/fs/README.md) | Measured routes, typed command parsing, validation, command tree and local invocation. The optional [fs.directive](packages/fs/directive) converts placement for core | Trusted host bindings and full terminal or HTTP service |
| [std](packages/std/README.md) | Read, list, glob and grep via portable providers with optional [atomic memory edits](packages/std/EDITING.md). Depend on `smithers-std` because Blood reserves `std` | Host enforcement, streaming peers and on-disk commits |
| [registry](packages/registry/README.md) | Flow and skill discovery, descriptor and pack validation, approval scopes, pinned source snapshots and restart checks | Host inventory, authenticated storage, compilation and module evaluation |
| [plugin](packages/plugin/README.md) | Typed startup and hook dispatch, declarative manifests, dependency ordering, [registry version checks](packages/registry/README.md), guarded bindings and capability checks | Dynamic modules, UI rendering and persistent handler effects |
| [evals](packages/evals/README.md) | Offline suites, repeated trials, baseline comparisons, gates, optimization and forecasting with typed scorers | Non-JSON values, host storage, real model providers and deadline enforcement |
| [smthrs](packages/smthrs/README.md) | Original four-line notice and a shared executable for native command aliases. Both can plan an upgrade from a supplied snapshot | Explicit failure replaces the JavaScript import side effect. No legacy runtime or source mutation |
| [migrate](packages/migrate/README.md) | Offline 0.x project inspection, 437 migration rules, ordered plans, run-state summaries, report export and reload | Static source subset. A host supplies compiler data for richer analysis. No rewrites or legacy execution |
| [fuzz](packages/fuzz/README.md) | Seeded integer and tuple laws, shrink steps, observations, replay tokens and versioned regression cases | Bounded runs with injected properties and corpus storage. General schema compilation and fiber simulation remain open |
| [ui-css](packages/ui-css/README.md) | 93 static exports, exact component cascade, token and status maps, class composition and data attributes | JSON values and ordinary keys. DOM injection and rendering belong to the host |
| [ui](packages/ui/README.md) | Server-rendered components, escaped content and accessible progress. 339 exact comparisons with pinned React markup | Static controls and layouts only. Interactive widgets, arbitrary attributes, hydration and event callbacks remain open |
| [ui-styleguide](packages/ui-styleguide/README.md) | Paper stylesheets, semantic colors, terminal palettes, CSS value checks, exact sRGB math and a red Bloody Smithers variant | Provides static CSS. Hosts render components, terminal widgets and syntax highlighting |
| [views](packages/views/README.md) | Sixteen home blocks, audience-specific dashboards, ranked documentation search, interaction and bridge contracts | Supplied snapshots and native components only. Guest code, installation, HTTP and live flows remain host concerns |
| [repo-view](packages/repo-view/README.md) | Browse source and unified diffs offline. Resolve symbols and lines, check UTF-16 edits, and project peer changes | Escaped text and simple syntax highlighting. Binary and combined patches, live collaboration and editor history remain open |
| [terminal-frame](packages/terminal-frame/README.md) | Typed frame protocol, streaming terminal transcripts, link confirmation and scriptless offline display | Output only. Live shells, terminals, connection management and input forwarding remain outside this port |
| [repo-targets](packages/repo-targets/README.md) | Build declarations, member closures, cycle and import rules, SDK roles and review inputs | Host supplies the file inventory, compiler facts and reviewer. Only the documented glob subset is supported |
| [build-infra](packages/build-infra/README.md) | Stage and recovery previews, injected state ownership, cache publication, leases, quarantine and retention | In-memory providers only. Actual deployments, state transfer, D1 integration and external locks require a host |
| [rpc](packages/rpc/README.md) | Nine Mythical routes, typed local server and file contracts, event streams, status and retry policies for 243 codes | Inject transport, authentication, event delivery and file sorting. Terminal and agent cards and browser URL edge cases remain open |
| [gateway](packages/gateway/README.md) | Eight read projections, follow frames, cursor checks, approval routing and diagnosis | A host supplies consistent authorized reads, persistence, polling and transport. Bounded complete event histories only |
| [effect-code-storage](packages/effect-code-storage/README.md) | Paged repository reads, Git reference advertisements, typed retry advice, streaming file checks and import plans | Recorded responses only. Live transports, synchronization and repository writes remain open |
| [effect-electric](packages/effect-electric/README.md) | Request and retry policy, checkpointed streams, guarded row projection, installation receipts and optimistic writes | Inject transport, clock and storage. Move-in and move-out application, database drivers, browsers and cross-tab coordination remain open |
| [effect-tanstack-db](packages/effect-tanstack-db/README.md) | Typed collections, atomic mutations, live queries, journal cursors, version checks and an outbox with injected storage and delivery | One queue per collection. No browser bindings, SQLite backend or automatic delivery |
| [app-core](packages/app-core/README.md) | One in-memory engine with CLI, GUI, SDK and MCP entry points, principal checks, transaction proposals, replay and subscriptions | A host supplies the journal and identity. Live transports and persistent sessions remain separate |
| [testing](packages/testing/README.md) | Typed fixtures, sequential conformance, journal and plan comparisons, replayed model responses and an independent workflow consumer | Concurrent races, live cancellation, process recovery and Vitest integration |
| [app-state](packages/app-state/README.md) | Pure plan tree, decisions, chat, shard sync, pin commands and trace replay against original simulator and archived Lean receipts | Hosted storage and identity, formal verification of the Blood implementation |
| [eval-agent](packages/eval-agent/README.md) | 23 declared cases, recorded responses, settled frames, character checks, grade, report and baseline decisions | Live subjects, JavaScript execution and checkpoint inspection |
| [eval-swebench](packages/eval-swebench/README.md) | Offline run and arm comparisons, wave totals, retry costs, pinned assessments and replay | Workload execution, raw measurement extraction, price feeds and report rendering |
| [scorers](packages/scorers/README.md) | Five native scorers, deterministic sampling, concurrent evaluation, checkpoint replay, observations, pruning and score gates | SQL adapter parity, general schema checks, hosted providers and rubric grading |
| [secrets](packages/secrets), [observability](packages/observability) | Scoped bindings, policy validation, arbitrary byte-stream redaction and local telemetry | HTTP forwarding, key rotation, audit persistence and external telemetry |
| [smithers-ci](packages/ci), [targets](packages/targets) | [OpenCode selector](docs/opencode.md), cache triage and deterministic proof validation | End-to-end authenticated evidence, training, hosted execution and settlement |
| [build](packages/build), [build-cli](packages/build-cli) | Explicit Bun targets, isolated inputs, content-addressed local cache, regression replay | General rule graph, remote workers and remote cache |
| [codemode](packages/codemode) | Read-only Bun file explanations and ranked Blood test outcomes through the Anomaly runtime or an injected Blood provider | No guest access to mutation tools |

## Prior inventory

The following inventory describes the baseline before the package split. Use the current additions above for changes to those entries.

The reference is Smithers `22e35152356d4d1a9f46e8e93a26be620af7a1a6` with Effect `4.1.1`. This inventory follows its declared workspace package paths. Blood's [README](README.md#verify) identifies executable fixtures, replay seeds, and the limits of each verified model. A native slice can pass those checks while the rest of its package still needs a port. [Pinned Smithers workspace](https://github.com/smithersai/smithers/tree/22e35152356d4d1a9f46e8e93a26be620af7a1a6)

## Core workflow packages

| Package | Native behavior exercised | Work needed for switching |
| --- | --- | --- |
| `@smthrs/artifacts` | Local binary content-addressed storage and verification, shared filesystem layout and publication fencing, and effect preflight | Remote tiers, transfer and retention, crash cleanup, and artifact-backed workflow outcomes |
| `@smthrs/canonical` | Canonical JSON and persisted key vectors, including numeric, surrogate, and duplicate-key cases | Schema adapters and JavaScript-only payload codecs used by flow declarations |
| `@smthrs/capability` | Claim parsing, normalization, bounded glob matching, permission and authorization previews | Apply grants and ceilings at every production dispatch boundary |
| `@smthrs/core` | Bounded Markdown discovery, skill and Markdown metadata, call planning and a replayable host | Callable declaration discovery and durable provider execution |
| `@smthrs/crypto` | Injected native digest and compatible key format | Full digest service contract and platform conformance |
| `@smthrs/database` | Native SQLite and the pinned engine migration ladder, including rollback and populated JS upgrades | Compose the remaining package ladders and implement supported remote backends |
| `@smthrs/engine` | Local compiled workflow execution, wake inventory, cancellation, and same-host recovery | Authored-flow execution, registration, remote routing, round and handoff execution, and cross-host recovery |
| `@smthrs/engine-store` | Attempts, durable waits, timers, approvals, and crossing evidence | Full engine-store boundary validation and compatibility across versions and backends |
| `@smthrs/flow` | Compiled actions, nested payload projections, branches, child workflows, filtered recovery, races, and versioned action import | General authored graph compilation, schema operations, and full flow result semantics |
| `@smthrs/flows` | Native compiled host services | Stable host and authoring APIs, exported together with platform conformance |
| `@smthrs/jj` | Injected workspace root, status, operation-pinned snapshots, and restore under shared Smithers workspace and store locks | Wire the service into workflow checkpoints and capability dispatch, and complete diff, workspace mutation, revert, operation restore, and browser host parity |
| `@smthrs/journal` | Fenced writes, retry receipts, compaction, and live NDJSON following | Complete event and redaction parity, in-process subscriptions, and all built-in projections |
| `@smthrs/kernel` | Effect tiers, authorization previews, scoped run and policy grants with durable journal replay | Shared permission decorators at every host dispatch boundary |
| `@smthrs/keys` | Canonical action and invocation keys and child identity | Remaining compiler and declaration key forms and version migration |
| `@smthrs/merge-queue` | | Approval-bound queue, required checks, bisection, fixes, and safety proof integration |
| `@smthrs/observability` | Typed CLI errors and journal evidence | Service-level tracing, metrics, redaction, and OTLP export |
| `@smthrs/patterns` | | Higher-order flow combinators and rollback orchestration over the native interpreter |
| `@smthrs/plan` | Scheduling and round projections, Unicode plan keys, structured effect analysis, keyed diffs, and executable import of effect-free graphs with attested actions | General authored graph construction and schema-aware flow-call binding |
| `@smthrs/plan-store` | Verified reads, first-writer admission, and atomic appends for verified plans in the pinned SQLite store, plus native initialization | Broader host conformance |
| `@smthrs/platform-browser` | | Browser-host compatibility for headless workflow operations and host conformance |
| `@smthrs/platform-bun` | Pinned Bun engine interoperability fixtures | Native host replacement and all Bun-backed host behaviors exercised |
| `@smthrs/platform-cloudflare` | | Worker host, Postgres, durable object alarms, and deployment tests |
| `@smthrs/platform-node` | Native local I/O, filesystem, clock, entropy, processes, and SQLite | Complete local host service and filesystem, process, HTTP, and transport conformance |
| `@smthrs/run-store` | Durable run state, lease fences, recovery, attempts, lineages, and revision-aware summaries | Full store conformance with multi-host recovery and retention under live use |
| `@smthrs/sandbox` | Blood Code Mode with real Linux gVisor verification | Provisioned remote runtimes, sandbox inventory, lifecycle conformance, and authenticated operations |
| `@smthrs/secrets` | Structured masking and journal redaction | Secret binding, egress replacement, cross-chunk scrubbing, and rotation |
| `@smthrs/step-cache` | Sealed SQLite cache writes and verified reads across runtimes | Full cache lifetime, workload policy, and remote storage |
| `@smthrs/sync` | | Read-path workspace sync protocol, independent server and client, and recovery |
| `@smthrs/time-travel` | Journal-projected lineage snapshot anchors, archive schema upgrades and queries, attempt and state history, rewind receipts, owner-fenced archive persistence, terminal recovery, atomic idle native rewinds, journal-backed Jujutsu forks with publication fencing and carried children, lineage traversal, checkpoints, crossing inspection, and compensation preflight | Coordinate full rewinds, automatically capture and restore workspaces, and execute compensations with interruption recovery |

## Agent packages

| Package | Native behavior exercised | Work needed for switching |
| --- | --- | --- |
| `@smthrs/agent` | Claim authorization preview, durable Anthropic and sandbox receipts, budgeted session execution with bounded conversation replay and compile-error correction, and operator wakes | General model routing, semantic context compaction, Control-driven wake routing, and typed workflow adapter |
| `@smthrs/chain` | Linked Code Mode replies, stable slots, and replay across budgeted agent session frames | General chain schedule, model attempt recovery, and compaction |
| `@smthrs/evals` | | Fixed-suite evaluation, baseline comparisons, and score gates |
| `@smthrs/fs` | Bounded directory access for discovery | Metadata routing, filesystem tool permissions, and schema-checked projections |
| `@smthrs/harness` | Authored Blood cell extraction, compiler-only validation and execution in gVisor, replayable read-only calls, completion or parking proposals, and a native session driver | Durable steering and semantic prompt compaction, configurable model routing, and full flow/tool catalog in the sandbox broker |
| `@smthrs/harness-detect` | Installed harness discovery, parallel version probes, sanitized account signals, model launch flags, and bounded OpenCode model listings | Native Windows host verification and local RPC integration |
| `@smthrs/integrations` | Canonical signal and external-event admission, typed provider error classification, and durable failure projection into the native retry policy | GitHub and Telegram adapters, authenticated delivery, reconciliation, and integrated workflow dispatch |
| `@smthrs/memory` | | Durable facts, notes, history, recall, and maintenance |
| `@smthrs/model` | Bounded SSE and NDJSON framing, typed model events, durable assistant-message and usage folding, finite JSON tool arguments, and a direct Anthropic Messages route with credential injection and streaming HTTP | Other provider protocols and credential stores, route selection, bounded retries, and quota scheduling |
| `@smthrs/model-host` | | Provider-neutral execution, durable chat, streaming and cancellation |
| `@smthrs/plugin` | | Native plugin resolution, injected hooks, and configuration execution |
| `@smthrs/registry` | Local descriptor discovery preview | Module descriptors, schema publishing, and registry resolution |
| `@smthrs/eval-agent` | | Offline agent regression and character evaluation |
| `@smthrs/eval-swebench` | | Native harness integration and the published benchmark scoring workflow |
| `@smthrs/scorers` | | Durable observations and typed workflow scorers |
| `@smthrs/std` | Injected read-only echo, line count, and run status tools plus explicit time and entropy | Standard tool catalog, host permissions, and end-to-end tool execution |
| `@smthrs/triggers` | Workflow timers and due-wake projection | Durable cron registration, channel dispatch, and restart behavior |

## Product, build, and shared packages

| Package | Native behavior exercised | Work needed for switching |
| --- | --- | --- |
| `@smthrs/app-core` | | Principal-bound core, generation of client contracts, and authenticated endpoints |
| `@smthrs/app-state` | | Port the shared plan, chat, and shard state machine with proof and client interoperability |
| `@smthrs/build`, `@smthrs/build-cli`, `@smthrs/targets` | Workflow graph scheduling | Build-specific declarations, hashing, sandboxed targets, cache, CLI, and action tests |
| `@smthrs/build-infra` | | Hosted cache and remote deployment compatibility |
| `@smthrs/cli` | Local catalog, compiled workflows, waits, control queries, and storage tools | Normal Smithers project and command surfaces, Remote Control, installation and release compatibility |
| `@smthrs/control` | Local catalog, run summaries, health, and cancellation | Remote Control, flow registration, authentication, and live projections |
| `@smthrs/gateway` | | Workspace gateway, supervision, authentication, and compiled clients |
| `@smthrs/mcp` | | Client transport, catalog projection, capability checks, and integration tests |
| `@smthrs/migrate` | Native SQLite initialization and pinned engine upgrades with JS interoperability | Reversible project migration, remaining packages, and an auditable rehearsal |
| `@smthrs/notifications` | | Durable queue, admission, channel integration, and journal projection |
| `@smthrs/effect-code-storage` | | Code Storage service and established-authentication integration |
| `@smthrs/effect-electric`, `@smthrs/effect-tanstack-db` | | Headless synchronization, shape validation, and mutation and query interoperability |
| `@smthrs/errors` | Closed integration error code catalog, documented message construction, and compatible JSON | Use the shared integration error through provider ingress and transport boundaries |
| `@smthrs/fuzz` | Blood seeded fuzzing and comparison against independent oracles | Port equivalent feedback-guided and deterministic concurrency test facilities |
| `@smthrs/repo-targets`, `smithers-ci` | Continuous Linux, Lean, sanitizer, and gVisor gates | Repository build and review contracts, incrementality, and CI release targets |
| `@smthrs/rpc` | Local JSON command interfaces | Exact RPC schemas, routes, authentication, and streaming clients |
| `@smthrs/testing` | Independent native, differential, and model fixtures | Reusable cross-platform host and service conformance |
| `smthrs` (`packages/smthrs-deprecation`) | | Published CLI installation and documented upgrade behavior |

## Workspace applications and release projects

| Package or path | Work needed for switching |
| --- | --- |
| `apps/bug-worker` | Compatible hosted bug intake, durable storage, and contract tests |
| `apps/debugger` | Preserve the non-UI catalog and MCP server interfaces for the debugger client |
| `apps/mvp` | Port the worker-side authenticated Control, agent, artifact, and workspace services |
| `apps/sh` | Port the terminal client and Cloudflare hub services |
| `.smithers/flows`, `.smithers/flows/coding`, `.smithers/flows/review` | Run representative repository workflows through the Blood authoring and engine entry points |
| `.smithers/flows/review/seeded-bugs`, `evals/authoring` | Reproduce scoring, fixtures, and corpus validation against the native runtime |

UI package paths include `packages/smithers/ui` and its `repo-view`, `terminal-frame`, `ui-css`, `ui-styleguide`, and `views` workspaces, plus `apps/maintainer-site`, `apps/site`, `apps/tui`, and `apps/vibelang`. The mixed applications above retain their headless contract work.

## Switch decision

A candidate needs representative existing projects to execute through the regular Blood entry points and preserve their results, durable state, side effects, interruptions, and retries. The migration rehearsal must show how to return the projects and their persisted state to Smithers JS. Each changed behavior needs a focused test, an independent or invariant-based fuzz check with replayable seeds, an end-to-end check, and formal evidence tied to the production boundary. Linux and macOS release checks, sandbox and host conformance, and a product-readiness review by an independent Fable reviewer are release evidence. Record that review against the exact candidate revision.
