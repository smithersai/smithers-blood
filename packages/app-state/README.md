# Smithers app state

`smithers.app_state` is the pure Blood reducer for [@smthrs/app-state at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/app-state). Add `Dep { name: "app-state" }` to a Blood package. It depends on `canonical` and requires no machine capabilities. The caller owns persistence, transport, authentication and the choice of trusted snapshots.

## Submit a command and replay its commit

The [consumer test](test/consumer.py) runs this snippet under guard and AddressSanitizer in an isolated package with no capabilities.

```blood
let initial = smithers.app_state.initial_shard_state()
let command = smithers.app_state.decode<smithers.app_state.Command>(
    r#"{"_tag":"PostMessage","messageId":"m1","author":"agent","body":"Ready"}"#
)?
let request = smithers.app_state.Envelope {
    epoch: 0, origin: "local", command_id: "request-1", command: move command,
}
let accepted = smithers.app_state.submit(initial, request)
assert accepted.result == .Accepted { first_seq: 1, count: 1 }
let retry = smithers.app_state.submit(accepted.state, request)
assert retry.result == .Duplicate { first_seq: 1, count: 1 }
let replica = smithers.app_state.apply_all(
    smithers.app_state.initial_replica(), accepted.state.log,
)
assert replica.cursor == 1 && replica.confirmed.chat.messages[0].body == "Ready"
let snapshot = smithers.app_state.canonical_json(accepted.state)?
assert smithers.app_state.decode<smithers.app_state.ShardState>(snapshot)? == accepted.state
assert initial.log.is_empty()
```

## Reducers

Use the snake_case names below in Blood. The encoded records use the original camelCase fields and flat `_tag` unions. A `Decision<E, Refusal>` is either `.Accepted { events }` or `.Refused { reason }`. Empty events mean an accepted no-op. `accepted` and `refused` also construct generic user decisions.

| Scope | Main operations | Behavior |
| --- | --- | --- |
| [Plan tree](src/plan.blood) | `empty_plan_tree`, `find_node`, `walk`, `decide_plan`, `evolve_plan`, `children_of`, `to_plan_nodes` | Checks the expected revision before node conditions. Upsert preserves existing parent and order. A move checks for cycles and broken ancestor chains. Assumption verification survives only at the same index with unchanged text. Sibling ties use UTF-16 key order. |
| [Chat](src/chat.blood) | `empty_chat`, `find_message`, `decide_chat`, `evolve_chat`, `is_terminal`, `chat_refusals` | Appends messages in commit order. Only the original author can extend an answer by prefix. A terminal status freezes body growth and run fields. Later notes can still update. Older or equal note versions have no effect. |
| Message metadata | `origin_of`, `run_of`, `metadata_of`, `question_owner`, `answer_owner`, `is_bridged`, `place_of`, `places_of` | Blood groups fields under `origin`, `metadata.run` and `metadata.notes` and flattens them on the wire. Sparse patches preserve omitted values. Placed bridge questions reserve two slots. An unplaced answer can find a question posted later. |
| [Pins](src/pins.blood) | `empty_pins`, `find_pin`, `decide_pin`, `evolve_pin` | Separate per-person state. Supply the expected person from a trusted source. A clear keeps a tombstone with its timestamp. A tied conflicting pin or an older pin cannot revive it. |
| [State machine](src/sync_reducer.blood) | `initial_app_state`, `decide`, `evolve`, `reference_machine`, `apply_optimistic`, `rebase_pending` | A command holds a plan or chat command. A commit holds a domain event. Optimistic events use sequence zero. Rebasing reports every decision and applies accepted events in order. |
| Shard | `initial_shard_state`, `receipt_key`, `submit`, `submit_in_place`, `bump_epoch` | The epoch fence comes first. The receipt key encodes both origin and command ID. A retry returns its original result range. A conflicting payload is refused. An accepted no-op reserves the next sequence with count zero. A refusal leaves no receipt. |
| Replica | `initial_replica`, `apply_commit`, `apply_in_place`, `apply_all`, `install_snapshot` | Applies only the next sequence in the same epoch. Reports duplicate, gap, stale epoch and epoch ahead separately. A snapshot replaces state only for a strictly newer epoch. |

The two `_in_place` helpers operate on a caller-owned mutable value and return the disposition. The other reducers preserve their inputs. Use `decide` or `submit` for untrusted proposals. `evolve` replays a trusted committed event, including historical events whose target no longer exists. Run-log frames in the separate `sync` package use different cursor and delivery rules.

## Wire boundary

Use `decode<T>(raw)` before admitting external JSON. The [checked decoder](src/wire.blood) adds schema constraints to Blood’s structural JSON decoding. It drops undeclared fields like the source schemas, checks required nullable keys, rejects explicit nulls for optional metadata and measures text in UTF-16 code units. It rejects duplicate object members and unpaired surrogate escapes throughout the input. The latter policy is stricter than upstream for legacy fields. `WireError` distinguishes malformed, ambiguous, invalid and oversized input.

Supported targets include `Command`, `DomainEvent`, their plan and chat variants, `PlanTree`, `PlanNodeState`, `Assumption`, `Milestone`, `PlanNodeStatus`, `Chat`, the message records and literal enums, `PinCommand`, `PinEvent`, `PinEntry`, `Pins`, `AppState`, `Commit`, `Envelope`, `Receipt`, `ShardState` and `Replica`. `decode<u64>` checks the nonnegative safe-integer schema common to plan orders and message counts. A decoded snapshot has the expected shape. The host must separately establish authenticity and consistency with its committed log.

The declared limits are 32,000 body units for posts and streamed updates, 16,384 data units, 96 summary units, 512 phase or arc units, 256 label units and 64 steps. Historical posted events and stored message bodies retain their upstream shape. Explicit bridge positions above 2⁵⁰ are ignored. Supply JSON-safe integer values to typed constructors and reserve room for the next sequence or revision.

`canonical_json`, `canonical_hash` and `sha256_hex` use the shared RFC 8785 encoder and standard SHA-256. Canonicalization operates on the JSON representation of a Blood value. Use `std.json.Value` for arbitrary JSON. Only finite numbers belong in an application record. The shared bounds are 2 MiB of input, 4 MiB of canonical output, depth 128 and 100,000 values. A long-running host should bound replay batches and retained history before serialization.

## Reproduce verification

From the repository root with Blood 0.0.30, run the native suites and the separate consumer.

```sh
blood check --all-errors packages/app-state/src
blood lint packages/app-state/src
blood test --guard --engine native --all-reaching packages/app-state/src
blood test --asan --engine native --all-reaching packages/app-state/src
python3 packages/app-state/test/consumer.py
```

The [offline differential](test/reference.py) requires Bun 1.4.5, a trusted Smithers checkout containing commit `ab9230be5db134584945d7306f01fb7b9ed36cc0` and a local installation of Effect 4.1.1. It extracts the original generator and existing Lean receipts into a temporary directory. It downloads nothing.

```sh
python3 packages/app-state/test/reference.py /path/to/smithers /path/to/node_modules/effect
```

The driver checks the generator digest, runs the pinned TypeScript simulator with its own invariants and compares the input, rolling and final checksums against the committed Lean receipts. A test-only Blood program reads the same synthetic operations over standard input. It compares every result code and SHA-256 hash of the touched state, each rolling checksum, and the final world hash. The corpus covers 500 traces and 36,825 operations. A separate comparison covers 806 schema cases and 192 pin commands. The Lean receipts are archived evidence. This test does not rebuild Lean or claim a proof of the Blood implementation.
