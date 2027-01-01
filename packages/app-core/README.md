# app-core

This package ports the offline core of `@smthrs/app-core` from Smithers `ab9230be5`. One in-memory engine serves CLI, MCP, GUI and SDK callers. A request goes through the same authorization, schema check, transaction and cause ledger regardless of its entry point.

## Save and read a note

Add `Dep { name: "app-core" }`. The host supplies a clock, typed handlers and a journal. This example uses one synthetic SDK credential, an in-memory journal and no I/O. Call `example.demo()` under `provide { std.sys.Clock.Test }` in a test.

```blood
namespace example;

pub layer Echo: smithers.app_core.Handlers {
    fn run(tag: str, payload: std.json.Value, mut tx: smithers.app_core.Tx)
        -> std.json.Value fails { smithers.app_core.Failed } {
        if tag != "note/write" { fail smithers.app_core.Failed { code: "unknown", detail: "unregistered handler" } }
        tx.put("notes", tx.subject(), payload)
        payload.clone()
    }
}

priv fn notes() -> smithers.app_core.Page
    needs { smithers.app_core.SmithersSdk } fails { smithers.app_core.CoreError } {
    smithers.app_core.SmithersSdk.read("note/list", .None)?
}

pub fn as_reader(engine: smithers.app_core.Engine, credential: smithers.app_core.RunCredential)
    -> smithers.app_core.Page needs { std.sys.Clock }
    fails { smithers.app_core.AuthRefused, smithers.app_core.CoreError } {
    provide { Echo, smithers.app_core.Journal.Memory, smithers.app_core.SmithersSdk.Bound(engine, credential) } {
        notes()?
    }
}

pub fn demo() -> smithers.app_core.Page needs { std.sys.Clock }
    fails { smithers.app_core.AuthRefused, smithers.app_core.CoreError, std.json.Bad } {
    let grants = smithers.app_core.sessions([
        smithers.app_core.Grant { credential: "demo", kind: .Sdk, subject: "reader", session: "local", capabilities: ["notes:write"] }
    ])?
    let payload = std.json.Value.parse(r#"{"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":false}"#)?
    let engine = smithers.app_core.make(smithers.app_core.Options {
        sessions: move grants,
        flows: [smithers.app_core.Flow { tag: "note/write", title: "Save a note",
            capabilities: ["notes:write"], payload: move payload }],
        projections: [smithers.app_core.Projection { name: "note/list", title: "Notes", collection: "notes" }]
    })?
    defer engine.close()
    let sdk = smithers.app_core.Sdk.make(engine, smithers.app_core.redact("demo"))?
    defer sdk.close()
    provide { Echo, smithers.app_core.Journal.Memory } {
        let _ = sdk.call("note/write", .Some(std.json.Value.parse(r#"{"text":"hello"}"#)?))?
    }
    as_reader(engine, smithers.app_core.redact("demo"))?
}
```

The application can request a narrower service. The host opens one SDK handle at layer acquisition and releases it when the scope ends. `SmithersCore.Bound(engine, evidence)` similarly supplies catalog, submit, read and changes for a single principal.

## Bind a caller

Keep `Engine`, raw grants, the GUI host strip and effect wiring inside the trusted host. Give application code a bound service. Give an untrusted client serialized requests and replies only. The package accepts synthetic local grants. It does not read files or environment variables, authenticate remote users, run subprocesses or open a transport.

| Host entry | Bound authority | Result |
| --- | --- | --- |
| `Cli.make(engine, session_file)` | Agent | `commands()`, generated `skill()`, and `run(argv)` with exit 0 for success, 1 for refusal, 2 for usage |
| `McpServer.make(engine, .Stdio, token_ref)` | Agent | `handle(wire)` returns a JSON-RPC reply or `.None` for a notification. `.Http` is another evidence label |
| `Sdk.make(engine, redact(value))` | Flow | `catalog()`, `call`, `read` and `changes`. Calls return `Reply.Page` or `Reply.Requested` |
| `Gui.make(engine, frame_session, plugin, person_session)` | Frame for dispatch and read, person for host presses | `palette()`, `actions()`, `host_strip()`, `dispatch`, `press`, `read` and `live` |

- `sessions` copies grants and plugin installations, rejects duplicates and intersects held capabilities with the grant ceiling. A frame also takes the installation ceiling. A missing installation grants no capabilities.
- `evidence_of` decodes MCP, Incur and GUI evidence. Claims inside request JSON confer no authority. SDK credentials must be constructed by the host. `redact` is an opaque wrapper. It provides no encryption or memory erasure.
- `Engine.open` mints and binds. `mint`, `authority`, `bind` and the door-specific open methods expose the same process-local protocol. A principal from another engine cannot authorize a call.
- A person-only flow excludes delegates. A protected flow additionally requires a single-use confirmation for its operation and canonical prompt hash. Use `engine.confirm` and `core.submit`, or invoke `gui.press` with `Press { confirmed: true }` after a real host confirmation. A frame can never supply that flag through `dispatch`.
- Receipt issuance requires `std.sys.Random` and a monotonic `std.sys.Clock`. Use a secure random provider outside deterministic tests. At 60,000 ms the token expires. A local redemption attempt consumes it, even on a session, operation or hash mismatch. Blood also checks the subject when two grants reuse a session label.

## Calls, commits and provenance

Use `make(Options)` to register `Flow` and `Projection` metadata, and `engine.register` to add entries. Catalog pages hold 64 entries. `entries(core)` follows all pages. CLI flag collisions and reserved names use `--arg.<field>`. MCP tool names replace `/` with `__` and ambiguous names are excluded from listing and refused on direct calls. Hiding a command never replaces authorization on submission.

A trusted `Handlers.run` receives the validated payload, tag and a draft `Tx`. Use `subject`, `act`, `get`, `rows`, `put` and `caused_by`. Drafts see their own writes. Return a JSON value or fail with `Failed`. Keep irreversible work out of this step. It runs before the journal determines whether a request is a duplicate. The engine serializes submissions, queries and publication with one mutex. Neither handler nor journal may re-enter that engine.

`Journal.Memory` allocates the next sequence. A custom `Journal.commit` must call `proposal.at_sequence(n)` before persisting the run, owner and writes atomically. It must return `.Committed { sequence: n }`, return an actual prior run as `.Duplicate`, or fail before persistence. Use the proposal subject, actor, operation and hash when binding a host idempotency key. Sequence numbers must advance, fit 15 decimal digits and avoid imported references. A duplicate needs a matching visible ledger receipt, ownership and prompt. The journal is trusted for the stored output and idempotency policy. Failed and duplicate submissions do not publish the new draft.

The `ref/cause` query takes `{"ref":"out/run-1"}`. The ledger keeps the first receipt for each output. Private provenance is only visible to its owner. Restrict the query separately with `cause_capabilities`. Flow privacy controls provenance, while projection access is controlled by its own capabilities.

To restore a host checkpoint, pass `initial_rows`, `initial_receipts` with their owners, and `initial_journal_seq`. The head includes the highest restored receipt sequence. Principals, confirmations and subscriptions remain process-local. `engine.snapshot()` is a canonical diagnostic for trusted hosts. It omits owners and credentials and cannot restore authority.

## Native boundaries

- Linear engine, client, live and change handles require `close()`. A change stream captures any initial catch-up and queues changed pages in commit order. Call `drain()` regularly and close each subscription. `live.current()` reads current rows and `live.subscribe()` starts at the original page cursor. This pull API replaces JS promises, callbacks and async iterators. There is no background event loop or persistent queue.
- Values are detached JSON. The registered schema uses `smithers.plugin.JsonSchema` and rejects unsupported schemas. Payloads, outputs and stored rows use limits of 65,536 encoded bytes, depth 32, 4,096 members per container, 16,384 values and 256 encoded bytes per key. Native admission also bounds evidence, flow schema data and restored rows, rejects malformed number tokens and rejects duplicate input keys. CLI JSON and MCP frames have a 2 MiB parse limit. Canonical responses and snapshots inherit the canonical package's aggregate limits.
- Application code supplies handlers, synthetic grants and any persistence. No JavaScript runs in this package, and the package requests no ambient host capabilities.

## Verification

From the workspace root with Blood 0.0.30, run the native suite. For the independent oracle, supply a trusted checkout containing the pinned Smithers commit and an existing `node_modules` directory with Effect 4.1.1. The script also needs Python 3, Git and Bun. It installs nothing.

```sh
blood test --guard --engine native --all-reaching --all-errors packages/app-core/src
blood lint packages/app-core/src
python3 packages/app-core/test/reference.py "$SMITHERS_CHECKOUT" "$NODE_MODULES"
```

The oracle creates a temporary workspace with a consumer that depends only on `app-core`, compiles the Blood examples here and runs the synthetic fixture through each door. It compares every step, exact canonical snapshots, generated CLI skill text and flags, MCP replies, CLI exits, SDK catalog, GUI lists and a protected press against the original TypeScript modules.
