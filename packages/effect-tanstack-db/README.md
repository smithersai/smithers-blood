# effect-tanstack-db

A native Blood 0.0.30 port of the collection, live query, journal and device
version contracts in `@smthrs/effect-tanstack-db` at Smithers `ab9230be5`.
Add `Dep { name: "effect-tanstack-db" }` and use `smithers.tanstack`.
The library requests no capabilities. A caller supplies any storage, journal
submission and delivery effects. No service starts in the background.

## A checked consumer

This example edits a typed collection, observes a filtered window and
recovers a queued write in the same memory layer. The test driver compiles
this exact block in a separate workspace with only the public dependency.

```blood
namespace notes_example;

@derive(std.Json)
@std.Json(deny_unknown_fields: true)
priv struct Note { id: str, priority: i64 }

priv fn key(n: Note) -> smithers.tanstack.Key { smithers.tanstack.text(n.id) }
priv fn valid(n: Note) -> bool { !n.id.is_empty() && n.priority >= 0 }
priv fn urgent(n: Note) -> bool { n.priority >= 2 }
priv fn rank(a: Note, b: Note) -> Ordering { b.priority.cmp(a.priority) }
priv fn schema() -> smithers.tanstack.Schema<Note> { smithers.tanstack.Schema { key, valid } }

test "read the latest urgent note" {
    let first = Note { id: "a", priority: 1 }
    let rows = smithers.tanstack.scoped("notes", schema(), [first.clone()]) { mut notes =>
        let query = smithers.tanstack.Query<Note> { predicate: .Some(urgent), order_by: .Some(rank),
            window: .Some(smithers.tanstack.Window {limit: 1}) }
        notes.with_live(query, .WithChanges) { mut table, sub =>
            assert table.read_rows(sub)? is .Some(initial) && initial.is_empty()
            let tx = table.update(key(first)) { mut draft => draft.priority = 5 }?
            assert table.persisted(tx)? && table.drain(sub)?.len() == 1
            table.read_rows(sub)? ?? []
        }?
    }?
    assert rows.len() == 1 && rows[0].priority == 5
}

priv layer Inspect: smithers.tanstack.Delivery {
    fn send(message: smithers.tanstack.Envelope) -> smithers.tanstack.Outcome {
        assert message.mutations.len() == 1
        assert message.attempt.ticket.idempotency_key == "edit-42"
        .Uncertain
    }
}

test "recover an uncertain send without resending it" {
    provide { smithers.tanstack.Storage.Memory, Inspect } {
        let box = smithers.tanstack.outbox("drafts", schema(), 1, ["save"], .Leader)?
        let ticket = box.transact("save", "edit-42", [.Insert { value: Note { id: "x", priority: 3 } }])?
        let attempt = box.dispatch(0)?
        assert attempt.is_some() && !box.settled(ticket)?
        let recovered = smithers.tanstack.outbox("drafts", schema(), 1, ["save"], .Leader)?
        assert recovered.sending() == attempt && recovered.dispatch(1)?.is_none()
    }
}

test "the source accepts a write before readers observe the installed rows" {
    provide { smithers.tanstack.Submissions.Memory, smithers.tanstack.Source.Buffered } {
        let journal = smithers.tanstack.journal("notes", schema())?
        defer journal.close()
        let note = Note { id: "x", priority: 3 }
        let tx = journal.submit([.Insert { value: note.clone() }])?
        let commands = smithers.tanstack.Submissions.drain()
        assert commands.len() == 1 && commands[0].transaction == tx
        journal.answer(tx, .Answer { through: 7 })?
        journal.accept(smithers.tanstack.Batch { snapshot: true, through: 7, changes: [.Insert { value: note.clone() }] })?
        assert journal.persisted(tx)? && !journal.reached(7)?
        journal.complete_receipt(7, true)?
        assert journal.reached(7)? && journal.is_synced(key(note))?
    }
}
```

## Collection and query behavior

- `Schema<A>` carries pure key and validation functions for owned, cloneable
  JSON rows. Use `text` or `number` to construct keys. Strings sort first in
  JavaScript UTF-16 order. Numbers must be safe integers. `decode_row`
  checks duplicate JSON members, Unicode, the row type, key and predicate.
  Use JS-representable numbers and deterministic encodings. Equality for
  change suppression uses the encoded row.
- `local` validates and copies all initial rows. `insert`, `update`, `delete`
  and `transact` validate a whole batch before installation. Repeated delete
  keys collapse in first-seen order. A missing key, invalid row or key-changing
  update refuses the batch. `transact` accepts an explicit sequential list of
  inserts, replacements and deletes. Local transactions settle immediately.
- `changes(true)` includes existing rows. `drain` returns every non-empty
  batch since the last drain, including the old row on an update. A delete's
  value is the removed row. `poll_row` consumes batches on a dedicated
  subscription, ignores deletes and detaches on the first match.
- `query` and `live` accept typed filter and comparator functions, an optional
  window and `find_one`. Equal ranks use key order. `join` is a snapshot
  equijoin with a typed selector. Windows require an ordering. `set_window`
  changes a window on an already windowed query. `read_rows` initially
  returns a publication even for zero rows, then coalesces changes to the
  latest view. Use `.WithChanges` or `.WithInitialChanges` for a separate
  lossless change queue on the view.
- `scoped`, `with_changes` and `with_live` release their resources on return
  and on propagated errors. Outside a scope the owner calls `unsubscribe`
  and `close`. Transaction and subscription handles refer to their creating
  instance. Give simultaneous owners distinct ids. Keep subscriptions drained
  or detach them, since lossless queues retain unread changes.

## Journal host protocol

1. Open a journal for a projection session. Feed full-row `Batch<A>` values
   with increasing, safe integer cursors. A snapshot replaces the base.
   Insert and update carry a full row. Delete carries the tagged `Key`.
2. Call `apply` for immediate installs. For a held install use `accept`, then
   `complete_receipt` with the same cursor and the actual installation result.
   `accepted` is the highest accepted batch. `committed` is the highest
   contiguous installed batch in source order. Cursors may skip numbers.
3. `submit` validates a transaction before invoking `Source`. A source can
   return a cursor, reject or defer the answer. With `Source.Buffered` drain
   the supplied `Submissions` service and answer each transaction once.
   `persisted` returns false until the answer's cursor is accepted. Its
   optimistic overlay stays until that cursor becomes visible. A rejection
   rolls back that write and yields `TransactionFailed` on receipt lookup.
4. `initial_sync` and `reached` are polls. A pending poll returns false.
   Call `stop(.Ended)` at end of stream to drain held receipts, `stop(.Failed)`
   on interruption, or `close` on release. An installation failure blocks all
   later installs. A cursor already installed remains reached. An unreachable
   future cursor fails with `JournalStopped` and the stop reason.

## Version checks and migrations

`registry` validates exact ids, non-overlapping synced families, retired
stores, payload keys and unstamped payload versions. Its epoch uses the pinned
52-bit FNV-1a construction. `declaration_of` includes retired entries.
`declared` requires the active kind and exact version. Use it before opening
a collection when a registry governs the device.

`fingerprint` accepts the JSON Schema document emitted for a row. It sorts
object keys and required fields, preserving other array order. Supply these
fingerprints as contiguous `History` entries in `Histories`. Synced stores
supply the current version, local stores supply the retained history, and
payloads start at one. `renamed` and `retired` list previous mutation names.
`Registry.review` compares the histories to a `Snapshot`, or to
`empty_snapshot()` on first use. It returns the check problems and proposes
an updated snapshot only if every issue is additive (`Unrecorded`). Review
a proposed snapshot before storing it. The fingerprint is a compatibility
check. It provides no authenticity guarantee.

`migrate_local` plans a typed conversion from older plain JSON rows to the
declared local version. The host supplies a pure conversion covering the
specified versions. A conversion can return `Unmigratable` with a reason.
Unreadable rows, validation failures and changed keys are set aside with the
original row by default. `discard = true` is an explicit opt-in to counting
and dropping them. The plan rechecks keys and the round-tripped result. The
host owns transactionality across applying the plan and stamping the version.

## Offline delivery and recovery

Use one `outbox` per collection and principal. Supply an allowlist of mutation
names and an explicit leader or follower role. The host is responsible for
leadership, role changes and a private storage namespace per principal.
`Storage.Memory` lasts for one provision. A durable host implements `read`
and atomic compare-and-replace of a complete collection checkpoint. It must
check any external leadership lease in the same write. On conflict or an
ambiguous storage error reopen from storage before proceeding.

- A returned `Ticket` means the write was admitted to storage. The optimistic
  view updates only after the write succeeds. `admission(name, key)` reads
  the open snapshot. `join_existing = true` checks that snapshot against
  storage before returning an existing ticket for that pair. Unqualified
  withdrawal refuses a key shared by multiple mutation names. Specify the
  name to withdraw exactly one queued write. In-flight sends are fenced.
- `dispatch(now)` claims the oldest eligible write and calls an explicitly
  provided `Delivery` once. The host supplies a consistent time unit, retry
  deadline, failure category and hold flag. `retry_now` releases backoff or a
  hold. Confirmation commits the rows. Refusal rolls back that write.
  `settled` returns false while pending and reports a typed failure for
  withdrawals and refusals.
- A crash after claiming or an uncertain reply leaves `sending()` populated.
  Reconcile that exact attempt with the destination before calling `resolve`.
  Never infer success from a missing reply. Use the idempotency key at the
  destination and send again only after resolving a known retry. Separate
  hosts cannot guarantee exactly-once delivery with storage alone.
- The native checkpoint stores base rows, pending edits and terminal ticket
  history. It rejects a changed collection/version, unknown active mutation,
  missing send phase, invalid stored change or inconsistent queue. A stale compare-and-replace
  cannot issue a send. Storage must be trusted, private and rollback-safe.
  Checkpoints and decoded JSON inputs are bounded at 2 MiB and 100,000
  values with the canonical package's nesting limit. Provision a fresh
  namespace when rotating a fully reconciled queue.

## Scope

This is a small in-memory implementation. Query results are recomputed and
local mutations stage row copies. Key searches, diffs and joins can be
quadratic. The native outbox is a strict FIFO per collection and permits only
disjoint pending row keys and unique live name/key pairs. Empty outbox writes
are refused. It supports explicit host-driven dispatch and recovery. The
checkpoint format is specific to this package.

Browser and SQLite persistence, browser leader election, cross-tab locking,
multi-collection transactions, automatic scheduling, parking, historical
TanStack value codecs, schema generation, indexes, general query expressions,
Effect fibers, telemetry and optimistic remote reads remain outside this port.
There is no JavaScript runtime dependency in the library.

## Verification

From the repository root with Blood 0.0.30, run the following checks. On
macOS use LLVM 23 clang for ASAN with the active macOS SDK.

```sh
pkg=packages/effect-tanstack-db
blood check --all-errors "$pkg"
blood lint "$pkg"
blood test --guard --engine native --all-reaching "$pkg"
blood test --guard --engine native --seeds 0:128 -k 'generated interleavings' "$pkg"
blood test --asan --engine native --all-reaching "$pkg"
python3 "$pkg/test/consumer.py"
```

For the offline differential, use a separate trusted reference directory
with the installed ESM runtime dependencies of Effect 4.1.1 and
`@tanstack/db` 0.15.1. Point `SMITHERS` at a checkout containing the pinned
commit and `REFERENCE` at that directory. The emitter reads only the
reviewed modules from Git, links their local imports and appends synthetic
scenarios. The native consumer receives inputs alone. Python compares the
complete observed output with the real reference results.

```sh
set -o pipefail
python3 "$pkg/test/reference.py" "$SMITHERS" > "$REFERENCE/oracle.ts"
bun --no-install --no-env-file "$REFERENCE/oracle.ts" |
    python3 "$pkg/test/consumer.py" --oracle
```

The comparison covers 800 mutations and query observations across 40
sessions, 24 finite journal streams, 48 out-of-order receipt schedules, 128
registries and 48 schema lock cases. Keys in this comparison use the native
tagged representation. The tests compare declared row data and omit
TanStack's virtual metadata. Native tests separately exercise interruption,
storage failures, migration plans and replay.
