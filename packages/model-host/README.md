# Model host

`smithers.model_host` runs a provider-neutral model turn against an injected, offline event source. It binds requests to durable execution IDs, projects provider events into chat frames and can publish a verified journal prefix. No provider implementation, account lookup, credentials, network client, shell or command runner is installed by this package.

The port follows [Smithers model-host at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/model-host). The native SQLite schema belongs to this package. TypeScript stores are outside its compatibility contract.

## Run and reopen a turn

Add `Dep { name: "model-host", caps: [.Fs], allow_ffi: true }` and direct dependencies on `model` and `database` with the workspace SQLite FFI opt-in. Add `flows` only if the caller uses the flow adapter. See the [executable consumer](src/usage_tests.blood) for a complete `Offline` layer. The short names below are relative to `smithers.model_host`.

```blood
provide { std.sys.SystemFs, smithers.sqlite.Native, std.Unsafe,
    std.mem.Arena, Offline, Observer.Silent } {
    let db = connect(path, true)?
    defer smithers.sqlite.close(move db)?
    let turn = Turn {
        execution_id: "draft-1", run_id: "review",
        request: provider_request("example", "Be concise.", [.User("Status?")]),
        sources: [Source { model_id: "example" }],
    }
    let first = run_model_turn(db, turn)?
    let again = run_model_turn(db, turn)?
    assert again.replayed && again.outcome == first.outcome
}
```

Use `connect(path, true)` once inside a trusted private directory. It creates an owner-only file exclusively. Use `connect(path)` on restart. It rejects a missing, altered or substituted table. `initialize(db)` is an explicit opt-in for a caller-owned SQLite writer. Retain the same store across retries, close owned connections and do not wrap host calls in outer transactions.

The host owns the request, approved source order, execution ID and run ID. Use a different execution ID for each independent turn. Reusing one with a different request, source list, run, grant, tool policy or prior usage fails with `Error.Conflict`. The empty source list returns the recorded model failure `NoRoute`. The provider may only use a source explicitly listed by this host.

## Event and outcome contract

- `provider_request` groups adjacent calls and results, preserving ordinary assistant messages. Supply already composed, trusted instructions. `for_source` changes the model ID and removes only `max_tokens` for a route that lacks support.
- `Provider.prepare` must deterministically reconstruct public request material, also on replay. A typed preparation failure follows the same fallback policy without opening a stream. `action_key` covers the projected request and prepared bytes using the upstream model encoding. Each successful `open` pairs with one `close`, including on cancellation and malformed output. `next` returns a typed model event, end, failure or cancellation.
- `Observer.progress` receives nonterminal live frames while the provider remains open. Keep this hook nonblocking and free of irrevocable actions. Replays do not repeat these progress callbacks. `Observer.cancelled` is checked around pulls. The provider owns its own deadlines and must cooperate with cancellation. A blocked pull cannot be preempted by this synchronous interface.
- `Outcome` carries frames, held calls, a typed failure, cancellation and the number of attempted sources. Inspect the failure and cancellation fields before using a result. A model abort is a terminal `cancelled` frame. Host cancellation or an interrupted provider produces no invented terminal. A completed but truncated answer has a `done` frame with an explicit error.
- A retry clears held calls, partial arguments, previous settlement and that attempt's usage. An unavailable source can fall back only before any event other than usage or retry. Even an empty delta or a start marker closes that option. Only authentication, rate limit, quota, transport, call timeout and provider-internal failures are eligible. The package never discovers, adds or authenticates another source.
- Settlement is required exactly once after the final retry. Usage can arrive after settlement. Valid input, output and cached-input counters are rounded separately and merged. Unsafe integers and overflowing totals are refused. Held tool calls retain argument text verbatim. Nothing here validates or authorizes them for execution.

## Recovery and publication

A conditional SQLite claim precedes provider work. A completed source either seals an outcome or records a fallback boundary with the usage already observed. No provider, observer or journal effect runs inside a SQLite transaction. The stored projection includes frames, held calls, counters and failure codes. It omits the original prompt, prepared request, raw provider trace and free-form failure messages. Output may itself contain sensitive text. Use sanitized fixtures and a protected directory. Checksums detect damage but cannot authenticate a database controlled by an adversary.

| Situation | Host behavior |
| --- | --- |
| Sealed execution | Verifies prepared keys and returns the same outcome without opening a provider. Treat `replayed` as recorded usage when accounting. |
| Between sources | Verifies earlier keys and resumes at the next source. |
| Crash after claim or failed result transaction | Returns `Error.Interrupted`. `inspect(db, turn, grant)` exposes the pending fence without provider access. An authorized owner can call `interrupt(db, turn, fence, grant)` to persist cancellation and reject a late result. A new attempt needs a fresh execution ID. This operation cannot undo provider work already started. |
| Changed binding or stale writer | Returns `Error.Conflict`. No existing result is replaced. |
| Refused provider-start callback | Records the failure without opening the provider. |

`produce(db, turn, grant)` requires a trusted `Journal` service. The grant contains only turn ID, generation and the original expected cursor. The host checks authorization and implements transport deadlines outside this package. Start acknowledgement precedes the first provider open. The native host drains and seals before sending durable frames. Live progress remains available through `Observer`. This timing differs from the upstream asynchronous callback queue.

Each commit contains one frame. Only an unreachable transport retries once with identical body bytes. A committed or duplicate receipt must match the frame, previous hash, run, leg, next position, batch and canonical SHA-256 digest. The local checkpoint advances only after that verification. Pass the same original grant on retry. The host verifies the persisted prefix, then resumes at its first missing receipt. Cancellation suppresses publication. A failed model stream can retain a nonterminal prefix. The pure `commit_body` and `receipt_for` functions support offline callback tests.

## Held calls and flows

`run_host_turn` starts the offline tool loop with a trusted, post-admission request. When a leg returns `pending`, inspect `pending.needs_results()`. Supply one `Reply` for each original need, in order, to `resume_host_turn(db, pending, replies)`. Each need includes execution ID, leg index, ordinal and the exact call. The host binds the next request to those results, limits each output to 16 KiB and 1,000 lines, and accumulates usage. On the eighth leg it emits `tool_limit` and requests no further work. Each call returns only that leg's frames. To restart, replay from the same root and supply the same previously accepted results. The caller retains those results. [Host tests](src/host_tests.blood) cover restart, refusal and the upstream message sequence.

`record_step(db, step, turn)` produces an opaque `Recording` on the SQLite-owning thread. Use `recording.node()` in a `flows.Flow`, then `provide { Recorded([move recording]) }` for execution. The worker checks the run ID, step, action and content-bound ticket. It sees no provider, connection or prompt in its action input. Failures and cancellation become failed steps. The [flow example](src/flow_tests.blood) exercises both outcomes. This is playback of explicitly recorded work. Planning a node cannot start inference.

## Deliberate limits

The implementation covers the offline turn, fallback, bounded held-call continuation and receipt contracts. It excludes model route and credential resolution, credential cutting, context selection, browser and account APIs, command dispatch, model probes, networking, telemetry, callback deadlines and the TypeScript server. All injected values must be trusted and credential-free. No underlying action is inferred from provider output.

Identifiers accept 1–160 UTF-16 code units without NUL. The host admits at most 16 sources, 16,384 events, 4 MiB of encoded events and 1,024 concurrent open tool calls per source. The frame budget is 6 MiB before the terminal frame. Each prepared body and its text are individually limited to 1 MiB. The canonical checkpoint encoder also limits total input to 8 MiB and 750,000 values, including individual body bytes. Each stored row is limited to 8 MiB. These bounds keep an offline fixture finite. They do not emulate an unbounded upstream stream.

## Verification

Run from the Blood workspace root with Blood 0.0.30.

```sh
blood check --all-errors packages/model-host/src
blood lint packages/model-host/src
blood test --guard --engine native --all-reaching packages/model-host/src
blood test --asan --engine native --all-reaching packages/model-host/src
```

The independent [oracle](test/reference.sh) takes a trusted Smithers checkout containing the pinned commit and installed directories for Effect 4.1.1, YAML 2.9.1 and Zod 4.6.7. It uses Bun with automatic installation disabled. It never updates that checkout.

```sh
bash packages/model-host/test/reference.sh "$SMITHERS" "$EFFECT_DIR" "$YAML_DIR" "$ZOD_DIR"
```

The harness stages only pinned sources in a disposable directory, narrows barrel exports, extracts the original harness timeout declarations and disables the optional Vibe engine telemetry wrapper. It runs the actual TypeScript model step, in-memory flow engine, `runModelTurn` and `runHostTurn` with deterministic offline streams and no command transport. Seven digests check the grouped request, 28 turn outcomes, callback bytes, final cursor, two complete host traces, 20 output-boundary examples and numeric-key tool schema ordering. Native tests independently exercise SQLite recovery, competing claims, cancellation, malformed receipts, stale completions and flow playback.
