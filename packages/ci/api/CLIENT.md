# Blood factory client

`ci.api.client` implements the portable client from `api/Client.ts` at
`ab9230be5db1`. A Blood `provide` scope connects the caller to one
`Backend`. No transport, storage or clock is required by the API package.

```blood
fn request_verification(oid: str, key: str) -> ci.api.client.Operation
    needs { ci.api.client.Backend } fails { ci.api.client.FactoryError } {
    let current = ci.api.client.settings()?
    let write = ci.api.client.Write { key: key.clone(), rev: current.rev }
    ci.api.client.verify(write, oid, .Some(true))?
}
```

Use a fresh key per logical write. If the outcome is unknown, look up
`ci.api.client.operation(.Key(key.clone()))?` before considering another
submission. The client never retries a write automatically. A
`FactoryError` carries the wire `body`, including the request ID and
optional current revision. Invalid input fails before dispatch. A success
that fails structural or semantic validation becomes a retryable
`unknown` error. A valid domain refusal keeps the backend's error body.

## Public methods

Each row uses the `ci.api.client` namespace. `invoke(name, raw_json)`
also accepts the original camelCase wire names and returns validated
`std.json.Value` data.

| Calls | Result |
| --- | --- |
| `status()`, `inspect(Inspect)`, `repair(Repair)` | Validated JSON detail record |
| `queue(PageInput)`, `repairs(PageInput)`, `cache_signals(CacheSignals)`, `cache_silences(CacheSilences)` | `Page` with validated items, next cursor and snapshot sequence |
| `settings()` | Public `Settings` |
| `operation(.Key(key))`, `operation(.Id(id))` | `Operation` |
| `events(after, limit)` | `EventPage` |
| `attach(write, history)`, `sync(write)`, `verify(write, oid, cold, speculative)`, `detach(write)` | `Operation` |
| `enqueue(write, pr, source)`, `withdraw(write, pr, source)`, `retry_repair(write, id)` | `Operation` |
| `configure(write, patch)`, `hint(write, text)`, `unsilence_cache(write, silence_id, reason)` | `Operation` |

The four list methods default to their empty input. Event arguments,
attachment history and verification flags default to `.None`. In a
`Patch`, `.Unchanged` omits the budget, `.Unlimited` clears it and
`.Minutes(n)` supplies a value. Passing `.None` to `hint` clears the hint.

## Ordered watch

Create a stream with `watch()` or `watch(saved_sequence)`. Each
`poll(mut stream)?` returns one `.Item(event)`, `.Pending` or `.End`.
Save `cursor(stream)` after processing the item. Buffered items precede
any further page request. A page with more data bypasses the wait hook.
An empty first page returns `.Pending`. A subsequent poll asks the backend
whether to read again. Suspend until a wakeup or schedule a later poll
when pending. The local bindings use nonblocking polling.

The client rejects repeated or decreasing sequence numbers, a mismatched
next cursor, and empty pages promising more. A failed read leaves the
last delivered cursor intact. An expired cursor is a domain error that
requires refreshing the caller's snapshot. `close()` ends the backend
session and wakes are reported as closed on the next wait.

## Local bindings

The optional `ci.local.client` bindings use the same command core and
require a trusted `Runtime` supplying milliseconds and dispatch delivery.

* Provide `Memory(move store, move principal)` and `Connected` for the
  in-process equivalent of `Factory.local`. The host can use
  `LocalBackend.store()` and `LocalBackend.update` to inspect or replace
  the trusted line under a lock. Keep this capability host-only because
  the store includes private settings. Dispatch runs after releasing
  the lock.
* Provide `Sqlite(db, move binding)` for an initialized private writer.
  `Binding` fixes repository, line, origin digest and principal. A trusted
  `Source` supplies the current snapshot and pinned attach or sync target.
  The client borrows the connection. The host opens and closes it.
  `ci.local.answer` commits before dispatch, and an idempotent replay
  never starts a second job. The host separately owns progress, settlement
  and recovery of outstanding operations. Neither binding launches a worker.

See the [in-memory example](../local/src/client_tests.blood) and
[SQLite restart example](../local/src/client_sqlite_tests.blood).

## Verification

The reference-only script compares all 20 method inputs and an in-memory
trace of replies, ordered events and dispatches against the native test
goldens. Point it at a trusted checkout of the pinned reference.

```sh
blood test --guard --engine native --all-reaching packages/ci/api/src/client*.blood packages/ci/local/src/client*.blood
bun --no-install packages/ci/api/test/client_compare.ts /path/to/reference/packages/ci
```
