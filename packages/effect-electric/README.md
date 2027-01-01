# effect-electric

Native Blood 0.0.30 support for consuming finite Electric shape batches.
This package ports the client and guarded projection contracts in Smithers
`@smthrs/effect-electric` at `ab9230be5`. It builds on
[`effect-tanstack-db`](../effect-tanstack-db/README.md). Both libraries have
empty capability lists. There is no default transport, clock, background
poller or remote mutation handler.

## A checked consumer

Declare dependencies on `effect-electric` and `effect-tanstack-db`. The
following consumer runs entirely on supplied data. The test driver builds
this exact block in a separate workspace.

```blood
namespace shape_example;

@derive(std.Json)
@std.Json(deny_unknown_fields: true)
priv struct Note { id: str, title: str }

priv fn key(row: Note) -> smithers.tanstack.Key { smithers.tanstack.text(row.id) }
priv fn valid(row: Note) -> bool { !row.id.is_empty() }
priv fn codec() -> smithers.electric.Codec<Note> {
    smithers.electric.Codec { schema: smithers.tanstack.Schema { key, valid } }
}
priv fn shape() -> smithers.electric.Shape {
    smithers.electric.Shape { id: "notes", identity: "local-fixture-v1" }
}
priv fn batch() -> smithers.electric.Reply {
    .Received { response: smithers.electric.Response {
        status: 200, handle: .Some("fixture"), offset: .Some("1_0"), schema: .Some("{}"),
        body: r#"[{"key":"opaque","headers":{"operation":"insert","txids":[7]},"value":{"id":"a","title":"Hello"}},{"headers":{"control":"up-to-date"}}]"#,
    } }
}

test "install, observe, and resume" {
    provide { smithers.tanstack.Storage.Memory, smithers.electric.Retry.Fixed(100, 2),
        smithers.electric.ShapeSource.Scripted([batch()]) } {
        let notes = smithers.electric.make(shape(), codec())?
        let listener = notes.subscribe()?
        let changes = notes.changes()?
        let .Held { receipt } = notes.pump(0, true)? else { assert false; return }
        assert notes.to_array()?.is_empty() && !notes.current_applied()?
        notes.complete_receipt(receipt, true)?
        assert notes.current_applied()? && notes.await_txid(7, 0, 1000)?
        assert notes.sync(listener)?.len() == 2 && notes.applied(listener)?.len() == 1
        assert notes.drain(changes)?[0][0].value.title == "Hello"
        notes.close()
        let reopened = smithers.electric.make(shape(), codec())?
        defer reopened.close()
        assert reopened.to_array()?[0].id == "a" && !reopened.current_applied()?
        let .Some(request) = reopened.next_request(1)? else { assert false; return }
        assert request.offset() == "1_0"
    }
}

test "a rejected host write rolls back its optimistic row" {
    provide { smithers.tanstack.Storage.Memory, smithers.electric.Submissions.Memory,
        smithers.electric.Writer.Buffered } {
        let notes = smithers.electric.make(shape(), codec())?
        defer notes.close()
        let ticket = notes.submit([.Insert {value:Note { id:"b", title:"Draft" }}])?
        assert notes.to_array()?.len() == 1 && !notes.persisted(ticket)?
        let host = smithers.electric.Submissions.drain()
        assert host.len() == 1 && host[0].operation == .Insert
        notes.resolve(host[0].ticket, .Rejected)?
        assert notes.to_array()?.is_empty()
        assert (try notes.persisted(ticket)) is .Err(smithers.electric.Error {code:.TransactionFailed,..})
    }
}

test "a scoped session releases its listeners on exit" {
    provide { smithers.tanstack.Storage.Memory } {
        let empty = smithers.electric.scoped(shape(),codec()) { mut notes =>
            let _ = notes.subscribe()?
            notes.to_array()?.is_empty()
        }?
        assert empty
    }
}
```

## Drive a session

1. Construct `Shape` with a stable collection id, a non-sensitive shape
   identity and a positive schema version. The identity must cover the
   trusted projection and principal. `Codec<A>` supplies the TanStack row
   schema and an optional pure `columns` function for renaming or parsing
   partial JSON columns. The host maps a request to its installed endpoint.
   The identity is opaque to the library.
2. `make` restores and claims a checkpoint. `scoped` also closes the
   collection when the callback returns or propagates an error. Provide
   `smithers.tanstack.Storage.Memory` for a single program, or implement
   that service with a trusted private store and atomic compare-and-replace.
3. For a synchronous host call `pump(now_ms)` with `ShapeSource`, `Retry`
   and storage. For an asynchronous host use `next_request(now_ms)`, then
   `receive(request, reply, now_ms)`. A request starts at offset `-1` or the
   prior resume position. Supply the actual response headers as
   `handle`, `offset`, `schema`, `cursor` and `retry_after`. One source
   request may be outstanding at a time. `receive_with` adds a callback
   after wire validation and before typed row conversion.
4. Supply `.Failed` for a failed request or interrupted body read.
   A complete malformed response is `.Received` and stops the main log
   before a bad position can be saved. A cancellation is `.Aborted`.
   `ShapeSource.Scripted` returns supplied replies in order and aborts
   after exhaustion. It performs no I/O.
5. A network error, 429 or 5xx publishes `Failed` and steps the injected
   retry policy. `Retry.Fixed(delay_ms, retries)` bounds retries.
   `Retry.Exponential(Backoff {})` starts at one second, doubles to ten
   seconds and takes a `Jitter` factor between 800 and 1200 per thousand.
   `retry_after_ms` parses delay seconds and the three HTTP-date forms.
   The server hint is a floor capped at 60 seconds. Pass Unix milliseconds
   for date handling. The host schedules the next call at `retry_at()`.
   `reconnect()` releases a retry wait or restarts a stopped session from
   its last installed position. It never advances time itself.

## Visibility and persistence

- The log requires a handle, offset and schema. Live polls require a cursor
  in place of the schema. A main 204 can advance a poll. A progressive
  subset requires a complete snapshot body and never certifies the main
  cursor. Enable `progressive` and supply a window to `next_request` to
  preview rows before the first main install.
- Opaque Electric keys identify patches, even when an update omits the
  row's application key. The codec must yield the original application key
  after merging. Invalid rows stop the session. Rows received before an
  `up-to-date` or `subset-end` boundary remain buffered. Rejected responses
  cannot overwrite the last committed position.
- Pass `hold = true` when an additional host installation must finish.
  `.Held` returns the receipt for `complete_receipt(receipt, installed)`.
  A later immediate install can return `.Queued` behind a held receipt.
  Queued installs drain automatically in source order. A failed receipt
  stops the session. The library writes the checkpoint itself after the
  supplied barrier opens. A failure in either step cannot certify a batch.
- `subscribe` opens two queues. `sync` drains request events, replaying
  one event to a late listener. `applied` drains newly certified receipts
  without replay. `current_applied` requires that the last accepted log
  response has installed in this session. An older receipt cannot certify
  a later failed request. `unsubscribe` or `close` releases the queues.
  `state` distinguishes active, retrying, stopped and closed.
- `changes`, `drain`, `query`, `live`, `read_rows`, `get` and `to_array`
  delegate to the actual TanStack collection. `detach` closes a TanStack
  subscription. A durable restore makes rows and committed transaction
  evidence visible immediately. A new successful request is needed for
  current-session certification.
- The checkpoint key is `smithers:electric:<id>`. It holds schema version,
  shape identity, revision, visible base rows, resume information, explicit
  transaction ids and snapshot visibility ranges. Higher schema versions
  start empty without decoding incompatible previous rows. Downgrades
  and mismatched identities fail closed. Each opener claims a new revision
  to fence previous owners. On a storage conflict or ambiguous storage
  error reopen from authoritative storage.
- `evict`, 409 and `must-refetch` discard the checkpoint contents and
  invalidate outstanding requests, receipts and speculative writes. A
  successful reset has no applied receipt. Late responses, a repeated
  completion, and replies to a closed collection cannot promote data.

## Writes and waits

`submit` validates a homogeneous transaction before invoking `Writer`.
The handler receives full modified rows for insert and update, and original
rows for delete. Return `.Persisted`, `.Rejected`, `.Deferred` or
`.AwaitTxId`. With the buffered writer, drain the submission queue and use
`resolve` exactly once per deferred ticket. An awaiting transaction can be
cancelled by rejection. Pending writes overlay the authoritative rows.
The host's response settles the write, while the shape remains the source
of persisted rows. Prefer `.AwaitTxId` when the row should stay optimistic
until its corresponding transaction arrives. Concurrent optimistic writes
to the same row are refused.

`await_txid` and `await_match` are explicit polls with caller-supplied
current time and deadline. Before the deadline they return false when
pending. Deadline expiry yields `AwaitTimeout`. Closure or a stopped session
yields `SyncFailed`. Transaction evidence includes PostgreSQL
`xmin/xmax/xip_list` visibility and explicit ids. A match sees an operation
and the partial columns delivered by the source. Up to 1,000 committed
changes stay in the current session's match history.

## Guard a finite log

`guard_response` and `guard_chunks` implement the buffered JSON part of
`ShapeProxy`. Supply a `RowAccess<T>` with the immutable decision context,
key columns, one validation callback and a row decision function.
`.Allow` retains a current row, `.Drop` withholds it and `.Replay` refuses
the response with a retry hint and no cursor. Use `.Drop` only when the
source guarantees a later replay if visibility changes.

The guard removes every top-level `old_value`, reduces deletes to key
columns and preserves valid controls. It validates bodyless 204, 205 and
304 replies and the complete 200 array. The byte limit defaults to 16 MiB
and can be lowered. The chunk helper validates UTF-8 across boundaries.
Malformed rows, missing keys and unsupported successful statuses yield
bodyless 502 responses. Failed or superseded validation yields 503.
Pass `sse = true` to `guard_response` to refuse a streaming request.
Only a successful projection retains the Electric cursor fields. Every
result carries `private, no-store`. Handle upstream error statuses separately.
The host must still choose the correct projection and enforce access.

## Boundaries

The host owns transport, cancellation, subscriptions to external changes,
the scheduler and the durable store. No HTTP server, live Electric client,
database driver, browser election, cross-tab eviction, SQL generation,
automatic database type parsing or Effect tracing is included. The package
uses its own single-writer checkpoint format. It accepts full JSON rows or
patches addressed by a stable wire key. It validates move-in/out event
syntax in `rows_in` and refuses to apply such events without the upstream
tag index. Progressive mode previews supplied finite subsets. The main
log supplies the authoritative full projection.

Use small projections. A log, subset or stored checkpoint is bounded at
2 MiB. Strict JSON paths reject repeated members, unpaired surrogates,
more than 100,000 values and excessive nesting. Transactions and windows
use safe integer ids and counts. The projection stages owned snapshots,
which can be expensive for large or long-held transactions. The host must
bound outstanding work and drain subscriptions. Transaction and match
polls observe installed evidence, including after a delayed installation.
This deliberately avoids acknowledging held results early.

## Verification

Run from the repository root with Blood 0.0.30. On macOS use LLVM 23 clang
and the current macOS SDK for ASAN.

```sh
pkg=packages/effect-electric
blood check --all-errors "$pkg"
blood lint "$pkg"
blood test --guard --engine native --all-reaching "$pkg"
blood test --guard --engine native --seeds 0:128 -k 'generated interleavings' "$pkg"
blood test --asan --engine native --all-reaching "$pkg"
python3 "$pkg/test/consumer.py"
```

The differential uses the pinned source, an isolated directory with
Effect 4.1.1 already installed, and in-memory request and response data.
Set `SMITHERS` to the checkout and `REFERENCE` to that directory.

```sh
set -o pipefail
python3 "$pkg/test/reference.py" "$SMITHERS" > "$REFERENCE/oracle.ts"
bun --no-install --no-env-file "$REFERENCE/oracle.ts" |
    python3 "$pkg/test/consumer.py" --oracle
```

The emitter links the original batch checks, retry policy, request logic
and buffered response projection. It uses only the request failure type
from the source module. The independent native reader receives inputs
alone. Python compares 201 requests, 450 batches, 259 retry headers and
228 guarded responses. The tests cover supplied data exclusively.
