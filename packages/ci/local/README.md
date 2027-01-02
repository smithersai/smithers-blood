# Local factory storage

`ci.local` persists a line outside the checkout, in a private SQLite database. It uses the [Blood database adapter](../../database) with prepared statements, WAL, foreign keys and a ten-second busy timeout. The host owns the directory and the database connection. Treat this file and the WAL as private. They can contain user guidance in plaintext.

## Transaction boundary

1. Use `let db = ci.local.open_checked(path)?` and `defer smithers.sqlite.close(move db)?`. This runs the [portable factory migration](../factory/src/schema.blood) with local tables for host facts, the event cursor and measurements.
2. Call `read` for one consistent snapshot. A new line starts with no attachment, no operations, no events and revision zero.
3. For changes, use `update`. It acquires the writer lock **before** reading. The [local host](src/host.blood) uses `answer` to allocate an operation ID from the repository, line and durable event sequence inside this transaction. A caller using [exchange](src/exchange.blood) directly must supply its own database-wide unique operation ID and manage its own dispatch.
4. The callback returns an optional replacement row and a result. An absent replacement leaves the database unchanged. Failure rolls back the whole transaction. Dispatch any work only after commit. Run external work outside the callback.
5. Record progress and terminal outcomes in new transactions. A successful operation lookup after a lost response returns the saved result.

The store keeps public preferences and the hint column separate. Only the public `hasHint` flag belongs in event data. Requests are indexed by principal, repository, line and key. A retry with the original body can recover the same operation for 30 days. The same key with another body conflicts. An operation ID belonging to another line cannot be overwritten. Keep input timestamps in nonnegative JavaScript-safe milliseconds and text columns at or below 16 MiB.

## Opening and upgrading the store

The host supplies an existing regular file in its trusted private directory. For a new line store, create an empty file exclusively. Check ownership, permissions and links before opening it. Keep the directory and files stable during inspection and stop other clients before administrative migrations.

`open_checked` reads `PRAGMA main.user_version` **before opening a writer**. The [version guard](src/store_version.blood) repeats the check on the writer before enabling WAL and inside `BEGIN IMMEDIATE`. Schema changes and the stamp commit together. Changing journal mode is a separate SQLite operation.

| Stamp | Writer behavior |
| --- | --- |
| 0 | Initialize an empty store or upgrade an unstamped store to version 2. A failed migration rolls back table changes and leaves the stamp at zero. |
| 1 | Upgrade to version 2 without rewriting facts, settings, requests, measurements or events. Earlier observations retain their original lineage, sequence and chain. The upgrade leaves missing positions and repair evidence absent. |
| 2 | Ensure required tables exist without restamping. Observations can include the journal step and digest alongside recorded repair evidence. A version 1 client refuses this store. |
| Greater than 2 | Refuse with `ci.local.LocalStoreVersionError { found, supported }`. Use a compatible binary. Never lower the stamp. |
| Negative | Refuse with a SQLite decoding error. |

Use `initialize_checked(db)` for an existing writer when the host already controls its compatibility. Opening a raw SQLite writer can itself create sidecars, so use `open_checked(path)` for the first access. The original `initialize` and line and measurement APIs report an unsupported version as `ci.local.Error.Invalid`. Busy and I/O failures retain their original error types. Every line or measurement operation checks the stamp in its transaction. A pinned older WAL snapshot cannot write across an upgrade. End that transaction and reopen with the version check.

`read` and `measurements` never migrate a database. They can read unstamped stores that already have the required tables. For an offline single-file copy, `smithers.sqlite.open(path, .Snapshot)` still rejects every sidecar. Live readers can participate in SQLite shared-memory coordination.

### Interrupted writes and copied databases

The narrow [version probe](../../database/src/user_version.blood) uses an immutable reader when there are no log bytes, including an empty WAL or leftover shared-memory index. With a nonempty WAL and existing index it uses a live read-only connection to see the latest committed stamp. SQLite can update coordination state in that existing index.

A nonempty rollback journal or a nonempty WAL without a populated shared-memory index causes `smithers.sqlite.Error { stage: .Snapshot, code: 20 }` before recovery or index creation. This includes some interrupted stores and incomplete copies. Retry after normal writers finish. If the error persists, preserve the database and all sidecars together. Use compatible SQLite tooling to recover and checkpoint a private copy, or restore a consistent backup. Never delete sidecars to force an open.

The [reopen and concurrency tests](src/store_version_tests.blood) cover Stage 7 P38, migration rollback, live WAL upgrades and borrowed connections.

## Resume an interrupted inspection

Repeat the original command in the same checkout, with the same line, key and options. For example, if the first attach was interrupted, these commands inspect its state and resume it.

```sh
smithers-ci op --key first-inspection --line main --json
smithers-ci attach --history 3 --key first-inspection --line main --json
```

The same procedure works for `sync`. If you omitted the key, repeating the method while work remains pending recovers the key for that principal. The command still checks the current grant and the entire request body. Use an explicit key if you also need exact replay after completion. The CLI recovers an implicit revision from the original operation, including for settings and hint changes. An explicit `--rev` is always honored. Reads never dispatch work. A conflicting write must wait for the pending operation to finish or expire.

The CLI holds a per-line OS lock from acceptance through settlement. A worker holds the lock exclusively. Settings and hints share it with each other so SQLite can serialize their revision checks and return an exact replay or a stale revision. Process exit releases the lock, including after a kill. Keep the lock file in place. Each attempt uses a fresh private Git directory. A forced kill can leave the previous directory behind. Recovery never adopts it.

The [recovery record](src/recovery.blood) stores a digest of the checkout and exact repository and line names. This prevents another checkout or a name with the same display slug from taking over a bound line. An existing unbound line acquires this digest on its first new write. The record pins the accepted Git tip, starting cursor, history limit and progress. It carries the next expected commit, window size and boundary while a journal write is outstanding. It contains no path, credentials, raw request, grants or hint. The separate private settings column still holds the user's hint.

The journal commits a decision first. The event transaction records its projection, advances progress and stages the following commit. If the process stops in between, the next writer checks the journal and projects exactly that missing step. A newer checkout tip is left for a later sync. If the pinned tip left first-parent history, the operation reports `history_rewritten`. A retry of an older unfinished operation without a saved target cannot safely resume it.

A successful sync requires the saved cursor and unsafe head to match the accepted tip, matching decisions for the active spine and a complete projection. This includes a sync with no new commits. A storage failure surfaces to the caller. No repository test command runs, and successful inspection gives no verification proof.

Run the restart suite against a native CLI from the workspace root.

```sh
mkdir -p dist
blood build ci.main -o dist/smithers-ci
python3 test/local_recovery_e2e.py dist/smithers-ci
```

The suite uses temporary repositories, real process termination and SQLite triggers to interrupt specific writes. It also checks expiry, lost responses, rewritten history, damaged decisions and separation between checkouts.

## Compatibility

The first portable migration preserves the eight tables and SQL statements of the pinned Smithers schema. This version retains its database-wide unique operation ID constraint. Existing numeric IDs remain readable. `l2_factory_local_cursor` preserves the last sequence when pruning removes the final event. Legacy readers derive their cursor from the remaining events and cannot recover an empty log's former position. Historical data already lost by such a reader cannot be reconstructed here.

Run the native tests with `blood test --guard --engine native --all-reaching packages/ci/local/src/`. The [SQLite cases](src/store_tests.blood) exercise reopen, two concurrent connections, rollback, stale writes, expiry, malformed storage and cursor retention. [The exchange test](src/exchange_tests.blood) recovers a settled operation after reopening, checks redaction and clears private guidance. [Schema tests](../factory/src/schema_tests.blood) compare the portable SQL to the reference digest.

## Project a consistent view

Build [ViewInput](src/view_model.blood) from one committed snapshot, its recorded decisions and actual attempts. [view_of](src/view.blood) checks proof identity against the snapshot and keeps unmeasured checks pending. A proof summary alone cannot establish an attempt's time, outcome or output.

### Show actual attempts

After authenticating an [audit](../execution/runner/README.md#audit-one-revision), the host can save a measurement on the line's SQLite writer. A measurement records an observation. It has no authority to move a head.

```blood
let observed = ci.local.view.Observation { complete: result.complete, at: now_ms, cold: call.cold }
let item = ci.local.view.measurement_of(result.proof, observed)?
ci.local.measured(db, repo, line, item)?
```

`initialize` creates the [LocalStore measurement table](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/api/LocalStore.ts#L126-L134) alongside the portable schema. The first write wins for each repository, line and proof ID. A write participates in the caller's transaction. `read` loads measurements in the same snapshot as the line, ordered by time and then by insertion. Rows survive request expiry and process restarts. The [storage tests](src/measurement_store_tests.blood) cover duplicate IDs, timestamp ties, rollback, line isolation and damaged rows.

For a running verification, [publish its measurement and terminal operation together](RECOVERY.md#publish-one-result). The host decides completeness and authenticates the full proof before storage. The reduced records retain enough information to check the time, indexes, per-unit uniqueness and counts. They cannot reauthenticate the original proof. For an in-memory projection supply oldest-first observations in `ViewInput.measurements` or `Snapshot.measurements`. Supplying a history that disagrees with a nonempty stored history raises a conflict.

The projection checks the current epoch and revocations. It never promotes a revision. The newest measurement in the active epoch determines the revision card. A failed rerun supersedes a previous success. The line status separately retains the exact proof that advanced the safe head, even across an epoch change, until that proof is revoked.

Check attempts follow the proof's row order and are limited to 32 per check. Missing rows leave a check pending or blocked. A fresh result without a passing try displays as reused. Failure messages are clipped at 512 UTF-16 units and remain valid UTF-8. The [reference cases](src/measurements_tests.blood) cover all 25 pairs of unit statuses across five retry histories. To regenerate the digest, run `bun --no-install packages/ci/local/test/measurements_reference.ts /path/to/smithers/packages/ci` against `ab9230be`.

The projection keeps all checks for cursor-based inspection. A check beyond the first hundred can block the revision and remains individually readable. [View tests](src/view_tests.blood) exercise the second page, invalid times, proof mismatches, missing signals, history and an aggregate proof with no attempt records.

## Keep repair history and cache health across restarts

Use [journal snapshots with local observations](RECORDS.md) when driving `advance`. The line transaction records first-seen signal times, silence changes and the latest open incident. Reads retain a closed incident's probes and recalculate the rolling 24-hour counts at the time of the request.

When a worker can advance the line concurrently, use `read_answer` with a read-only journal source. The reader reserves the local transaction first, then reads the committed journal state and decisions in one snapshot. The source must finish its journal transaction before returning and must never reenter the local database. Writers release the journal transaction before committing their local progress. [Two-connection tests](src/read_answer_tests.blood) verify that a concurrent writer cannot publish during that read and that source failure releases the lock.
