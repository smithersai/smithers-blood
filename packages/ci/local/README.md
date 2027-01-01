# Local factory storage

`ci.local` persists a line outside the checkout, in a private SQLite database. It uses the [Blood database adapter](../../database) with prepared statements, WAL, foreign keys and a ten-second busy timeout. The host owns the directory and the database connection. Treat this file and the WAL as private. They can contain user guidance in plaintext.

## Transaction boundary

1. Open a writer and call `initialize`. It runs the [portable factory migration](../factory/src/schema.blood) with local tables for host facts and the event cursor.
2. Call `read` for one consistent snapshot. A new line starts with no attachment, no operations, no events and revision zero.
3. For changes, use `update`. It acquires the writer lock **before** reading. Call [exchange](src/exchange.blood) with that row, caller grants, a trusted view and an operation ID unique across the database.
4. The callback returns an optional replacement row and a result. An absent replacement leaves the database unchanged. Failure rolls back the whole transaction. Dispatch any work only after commit. Run external work outside the callback.
5. Record progress and terminal outcomes in new transactions. A successful operation lookup after a lost response returns the saved result.

The store keeps public preferences and the hint column separate. Only the public `hasHint` flag belongs in event data. Requests are indexed by principal, repository, line and key. A retry with the original body can recover the same operation for 30 days. The same key with another body conflicts. An operation ID belonging to another line cannot be overwritten. Keep input timestamps in nonnegative JavaScript-safe milliseconds and text columns at or below 16 MiB.

## Compatibility

The first portable migration uses the same eight table names and SQL statements as Smithers. `l2_factory_local_cursor` preserves the last sequence when pruning removes the final event. Legacy readers derive their cursor from the remaining events and cannot recover an empty log's former position. Historical data already lost by such a reader cannot be reconstructed here.

Run the native tests with `blood test --guard --engine native --all-reaching packages/ci/local/src/`. The [SQLite cases](src/store_tests.blood) exercise reopen, two concurrent connections, rollback, stale writes, expiry, malformed storage and cursor retention. [The exchange test](src/exchange_tests.blood) recovers a settled operation after reopening, checks redaction and clears private guidance. [Schema tests](../factory/src/schema_tests.blood) compare the portable SQL to the reference digest.

## Project a consistent view

Build [ViewInput](src/view_model.blood) from one committed snapshot, its recorded decisions and actual attempts. [view_of](src/view.blood) checks proof identity against the snapshot and keeps unmeasured checks pending. A proof summary alone cannot establish an attempt's time, outcome or output.

The projection keeps all checks for cursor-based inspection. A check beyond the first hundred can block the revision and remains individually readable. [View tests](src/view_tests.blood) exercise the second page, invalid times, proof mismatches, missing signals, history and an aggregate proof with no attempt records.
