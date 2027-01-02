# Smithers testing for Blood

`testing` exposes `smithers.testing` for deterministic plan assertions, journal
checks, sequential engine conformance and recorded model replay. The behavioral
reference is `@smthrs/testing` at Smithers `ab9230be5db134584945d7306f01fb7b9ed36cc0`.
The package grants no host capabilities, even for its tests. Its dependencies are
`plan`, `model`, `canonical` and `crypto`.

## Use from another package

Declare `Dep { name: "testing" }` and any packages whose types you use directly.
This example also uses `plan` and `model`. The external consumer test extracts
and compiles this block unchanged.

```blood
namespace review_fixture;

test "check a native graph and an observed journal" {
    let text = smithers.plan.Schema.make(r#"{"type":"string"}"#)?
    let leaf = smithers.plan.Node.succeed("answer", smithers.plan.Payload.literal("A")?, text)?
    let graph = smithers.plan.build("demo", "example", leaf)?
    let plan = smithers.testing.from_graph(graph)?
    let checks = smithers.testing.expect_plan(plan)
    checks.node_count(1)?
    checks.node("root")?.key("key1_da1a6d3e31e9acf9ecc645a75a048cbec9ef696870dac5c3a21bcb9479b497f8")?
    checks.edges([], true)?
    let entries = smithers.testing.decode_journal(r#"[{"index":3,"stepKey":"publish","kind":"effect",
        "outcome":"completed","value":{"idempotencyKey":"example-1"}}]"#)?
    let log = smithers.testing.expect_journal(entries)
    log.terminal(.Completed)?
    let effect = log.effect("publish")
    effect.at_least_once()?
    effect.journaled_at_most_once()?
    effect.idempotency_key("example-1")?
}

test "run the sequential reference cases in isolated subjects" {
    for pin in smithers.testing.sequential_suite() {
        provide { smithers.testing.EngineSubject.InMemory(smithers.testing.Memory.new()) } {
            pin.run()?
        }
    }
}

test "feed a recording through the native model transcript" {
    let request = smithers.model.ModelRequest { model_id:"local", system:[], messages:[],
        tools:[], params:smithers.model.GenerationParams {} }
    let call = smithers.testing.RecordedCall { request:request.clone(), model:"local",
        events:[.TextDelta {id:"a",text:"ok"}, .Settle {stop_reason:.Stop}] }
    let fixture = smithers.testing.Fixture {calls:[move call]}
    let tape = smithers.testing.replay(fixture,true)?
    provide { smithers.testing.ModelLike.Recorded(move tape), std.sys.Random.Fixed } {
        let result = smithers.testing.collect(request)?
        assert result.message.content[0] is .Text {text:"ok"}
        assert smithers.testing.ModelLike.unconsumed().is_empty()
    }
}
```

## What the checks mean

- `from_graph` consumes an existing checked `smithers.plan.Graph`. It reads
  dependency edges from the native calls. `from_drafts` accepts typed material
  with the node kind in `body._tag` plus explicit edges. `keys` derives sealed
  content keys in declaration order with position-sensitive literal, pending,
  reference and projected inputs. Dependency keys must already exist.
  Layers and capabilities are NFC-normalized sets. Other tiers use the run-local
  ordinal identity with default run ID `plan`. Duplicate draft IDs fail.
- `Plan.ordered`, `Plan.render` and `matches_snapshot` preserve the upstream
  UTF-16 sort order, label quoting and line diff. Node checks cover keys, tier,
  boundary mode, placement by tag or exact options and effect multisets.
  Edge tests use pairs as set members, with subset or exact matching.
  `covers` accepts whole-ID wildcard patterns where only `*` is special.
  `expect_key_goldens` compares a named subset. `expect_pure` takes a stored
  `fn() -> Result<T, Failure>`. Ambient service dependencies are compile-time
  errors and an unsuccessful result raises `.PurityViolation`. Snapshot strings can contain
  raw declaration data and line breaks. Keep them in the test environment.
- `expect_journal` sorts a copy by index and keeps tied entries in input order.
  `executed_in_order` is a subsequence check. `prefix` includes the supplied
  index. Effect counts only consider rows whose kind is `effect`, regardless of
  outcome. A missing idempotency key takes precedence over a conflicting key.
  `exactly_once` always fails with `.ExactlyOnceUnsupported`. A journal cannot
  prove the number of downstream side effects.
- `first_divergence` and `assert_no_divergence` compare the original order,
  checking index, step key, kind, outcome and value in that order. A missing
  entry reports the surviving entry's index. An absent value, explicit null,
  positive zero and negative zero stay distinct. Object field order is immaterial.
  Use `decode_journal` or `entry` for constructing entries and `JournalEntry.value()`
  to inspect presence. Typed `Error.code` and optional expected, actual, pin,
  index and field carry diagnostics. Messages use native wording.
- `decode_fixture` validates the model ID, requests, event arrays and optional
  failures at the wire boundary. The typed `Fixture.index().lookup` is a
  non-consuming first-writer lookup. `canonical_request_digest` returns
  canonical JSON text and excludes cache hints. It contains the prompt, so keep
  it private. `ModelLike.stream` claims a whole call atomically. In loose mode
  the first unclaimed matching shape and model wins. Strict mode checks only
  the next open call. Wrong-model and unscripted requests consume nothing.
  Reading `EventStream.next` yields recorded events before any typed failure.
  Opening and then abandoning a stream consumes that occurrence. A fresh
  `replay` resets consumption. `collect` feeds the actual model transcript
  reducer and uses the caller's Random service only for the transcript map.
- `EngineSubject` is the injection point for run, result, journal, interrupt
  and resume. The subject must call `Probe.invoke` only when a step body runs.
  The harness owns the counters. Each pin should receive a fresh subject.
  `Memory` is a sequential reference store with per-execution sealed reuse,
  unsealed occurrence identity, idempotent joins, payload conflict detection,
  suspension, and terminal abort or failure. Keep the same `Probe` when
  replacing an engine to resume suspended work. The stored completed outputs
  drive replay. An unavailable subject fails explicitly.

## Limits

This port covers JSON data and the five sequential Identity and Replay pins.
It does not certify fiber cancellation, race loser interruption, crash durability,
concurrent owners or SQLite persistence. The in-memory interrupt operation
aborts a suspended frontier. Data-only step behaviors replace JavaScript
closures. The public Blood flow example below checks actual local execution
separately. No runtime wrapper for Vitest, live recording, network, provider,
container, fault injection or process management is included. Purity follows
Blood's declared services and package grants. A successful pure plan is not
proof that an arbitrary external workflow is side-effect-free.

Use the decoding helpers for fixture input. JSON parsing is bounded at 2 MiB,
100,000 values and 128 levels, with duplicate object names and lone surrogates
refused. Request and snapshot formatting follows JavaScript integer-key order.
Object keys such as `__proto__` remain ordinary data in Blood, even in plan
snapshots where JavaScript object assignment can discard such a key.
The typed model wire rejects shapes that would lose fields or change on decode.
The stricter wire check can reject inputs an upstream schema would silently
project. Only use small, synthetic fixtures. Directly constructed native values
must satisfy their declared schema. No fixture is read automatically.

## Reproduce

The two consumers use the [compiler package graph](../../test/consumer_workspace.py) to stage only reachable packages. The workflow variant includes the engine store and its artifact dependency. The basic variant needs neither. Run `python3 -B test/test_consumer_workspace.py` to check both dependency sets.

From the repository root with Blood 0.0.30 on the path, run

```sh
blood check --all-errors packages/testing
blood lint packages/testing
blood test --engine native --guard --all-reaching packages/testing
blood test --engine native --asan --all-reaching packages/testing
python3 packages/testing/test/consumer.py
python3 packages/testing/test/consumer.py --workflow
```

The first Python command tests this README in a temporary consumer workspace
and verifies that the compiler rejects a service-dependent planning function.
The second builds an independent consumer over `smithers.flow.from_graph`,
`SchemaActions` and the local workflow engine. It checks an observed successful
two-step trace from a serialized plan, refusal before dependent dispatch, and
contract drift before any handler runs. Its temporary workspace launcher
allows the existing SQLite packages' FFI declarations during test discovery.
The tests use an in-memory observation layer and open no database.

With an existing Smithers checkout containing the pinned commit, Bun and an
installed Effect 4.1.1, run the differential offline. Set `EFFECT_JS` to the
absolute path to Effect's `dist/index.js`. No dependency install is performed.

```sh
set -o pipefail
temp=$(mktemp -d)
trap 'rm -f "$temp/oracle.ts"; rmdir "$temp"' EXIT
python3 packages/testing/test/reference.py "$SMITHERS_CHECKOUT" --effect "$EFFECT_JS" > "$temp/oracle.ts"
bun --no-install --no-env-file "$temp/oracle.ts" | python3 packages/testing/test/consumer.py --oracle
```

`reference.py` reads reviewed modules with `git show` and links their original
assertions, fixture projection, replay, memory engine, sequential cases and
canonical serializer. The oracle supplies graph accessors over synthetic draft
data and uses Node's SHA-256 primitive. The native observer receives inputs only.
The comparison checks 192 journal scenarios, 72 plans including rendered text
and content keys, 32 replay sequences of eight requests each and the full
operation transcripts of the five sequential pins. The fixtures and observer
are separate from the implementation.
