# Notifications

`smithers.notifications` stores model input in the engine's SQLite journal. A producer admits a notification to a run. A consumer promotes it at a named turn boundary and gets back data to act on. Repeating a boundary returns the same delivery, even after a restart. The package does not open a network connection, contact a person or execute a steering instruction.

## Use a local queue

Add `Dep { name: "notifications", allow_ffi: true }` and the existing `database` dependency with FFI enabled to the consuming package. The package that provides the SQLite layer declares `.Clock` in its capabilities. Initialization also uses `engine-store` and the host's filesystem and randomness. The host supplies a writer connection to an engine database initialized with `smithers.migrations.run(path, .Engine)`. The [restart test](src/queue_tests.blood) creates a private temporary database, opens it twice and checks the receipts. This example uses an already open connection.

```blood
fn next_turn(db: smithers.sqlite.Connection, actor: str) -> smithers.notifications.DrainReceipt
    needs { smithers.sqlite.Native, std.Unsafe, std.mem.Arena, std.sys.Clock }
    fails { smithers.notifications.NotificationError, smithers.notifications.steer.Error,
        smithers.journal.JournalError, smithers.sqlite.Error } {
    let payload = smithers.notifications.steer.encode(.Message { body: "Review the failing test." })?
    let notice = smithers.notifications.human_steer("run", "review-17", actor, payload)
    provide { smithers.notifications.NotificationQueue.Sqlite(db, smithers.notifications.Options {}) } {
        let receipt = smithers.notifications.NotificationQueue.admit("run", notice, .Some(1))?
        if receipt.decision == smithers.notifications.Decision.RejectedFull {
            fail smithers.notifications.NotificationError {
                code: .NotificationFull, message: "Retry this ID after a drain.",
            }
        }
        smithers.notifications.NotificationQueue.drain(smithers.notifications.DrainInput {
            run_id: "run", target_lineage_id: "run", boundary: "turn-4", would_idle: false,
        })?
    }
}
```

The host authenticates the actor, chooses the authorized run and lineage, and owns its connection. Producer attribution is data only. The layer borrows a single connection, so concurrent clients should open separate connections. `NotificationQueue.Noop` reports `notification_unavailable` even on reads.

## Admission and promotion

| Input | Behavior |
| --- | --- |
| Human steer | Deliver all eligible steers at the boundary, in admission order. |
| Human follow-up | Deliver one queued item only when the run would idle and no steer was promoted. |
| System event | Queue it. If a coalescing key exists, replace the pending event with that key on that lineage and keep its original sequence. |
| Explicit `ids` | Promote eligible named steers only. An empty list is meaningful. It does not fall through to queued work. |
| `cutoff_seq` | Include steers admitted at or before this sequence. A named drain uses its ID list instead. |

The default capacity is 128 pending items per run. Coalescing and edits can replace an existing slot at capacity. `RejectedFull` writes no journal event and consumes no ID. Retrying the same ID and content returns its original receipt. Reusing an ID for different content fails. Before redaction, the queue computes separate SHA-256 fingerprints of canonical input and of the same input with its payload cleared.

A higher positive version edits only the payload of a pending item. The replacement stays in its original position. A stale version returns a duplicate. An edit after delivery returns `consumed` with the stored notification. Legacy records without fingerprints are compared using their persisted content. A redactor that changes an address aborts the transaction.

The delivery key is the run plus the percent-encoded lineage and boundary. A boundary is recorded even when nothing qualified. Use a fresh boundary to request a new decision. For a duplicate receipt, prevent repeated downstream effects in the consumer.

## Replay and transactions

- `NotificationQueue.pending(run_id)` reconstructs pending items from filtered journal pages. Each operation folds a consistent snapshot. No cache survives a transaction or requires invalidation on rollback.
- `derive(entries)` and `reduce(state, entry)` consume a single run in journal order. Replay applies recorded decisions without truncating them to the current capacity. Foreign and structurally unreadable records are ignored. Source matching scopes the records and supplies no proof of authority.
- The writer reuses [the engine journal adapter](../engine-store/src/journal_notifications.blood). It accepts only admission and promotion shapes and derives the exact source and event names. No workflow lifecycle type can be selected through it. The caller owns access control for this unfenced producer path.
- The default layer owns a transaction, using `BEGIN IMMEDIATE` for a write. To compose inside an existing writer transaction, choose `Options { transaction: .Join }`. The layer uses a savepoint. Publish results only after the outer commit. A compacted history returns the journal error rather than guessing at missing decisions.
- `steer.decode` reads Message, Seat, Thinking and Tools payloads from human input, including the old body-only message shape. A system event cannot become a steering instruction through this decoder. New `outside_change` admissions are refused. Persisted outside changes remain readable and stay queued through park boundaries.

## Inbox

`smithers.notifications.inbox.route(fact, may_read)` gives the launcher their own state and converts `NeedsYou` to `Waiting` for watchers. The first preference for a principal wins. Attention-level watchers receive quiet updates. `audience` returns the authorized watcher IDs. Supply an access predicate at the time of routing. Only use `inbox.everyone` for a genuinely unrestricted audience.

`raises` evaluates state changes. `ack` advances read, dismissal and hiding versions independently without moving them backwards or beyond the notice version. A newer version can be visible and unread again.

## Verification and limits

```sh
blood test --guard --engine native packages/notifications/src
blood test --asan --engine native packages/notifications/src
blood lint packages/notifications/src packages/engine-store/src/journal_notifications.blood
bun --no-install --no-env-file packages/notifications/test/reference.ts "$SMITHERS_ROOT"
```

The [independent comparison](test/reference.ts) uses Smithers `ab9230be5` with its local Effect, canonical and crypto dependencies. An in-memory journal runs the original TypeScript queue, projection and inbox. The [native fixtures](src/reference_tests.blood) compare 128 reducer transitions, 45 routing cases, 64 receipts and reads, all 44 journal payloads and every resulting projection. The SQLite tests separately cover redaction, rollback, source collisions, reopen, two connections and more than one page.

This port uses integer capacities, versions and sequences. The native journal's 64-level, 100,000-value and encoded byte limits may reject input before the TypeScript queue's outer size limit. Native strings must be valid UTF-8. Error codes and paths are typed, while diagnostic wording is native. Reads replay retained history on each operation. Alert policies, channel retries, background workers and external sinks are outside this package.
