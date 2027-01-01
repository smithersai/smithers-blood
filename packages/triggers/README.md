# Local schedule triggers

`smithers.triggers` runs a single UTC scheduler tick against a local SQLite ledger. Every scheduled start passes through a caller-provided `Runner`. The package has no ambient clock, process launcher, network client or background worker.

## Try a restart

From the workspace root, with Blood 0.0.30 and Python 3 on your path, run

```sh
python3 packages/triggers/test/restart.py
```

The [driver](test/restart.py) builds the [Blood consumer](test/consumer.blood.in) as its own package in a temporary workspace. One process reserves an hourly occurrence and exits before starting it. A second process observes the live lease. A third recovers it exactly five minutes after the claim. Two more settle and replay the same occurrence. The test expects one synthetic start and one retained completion. It does not launch a job.

## Use the public API

Add `Dep { name: "triggers", allow_ffi: true }` and `Dep { name: "database", allow_ffi: true }` to the host, with `ffi: .Some { value: Ffi { symbols: [] } }`. The [consumer](test/consumer.blood.in) shows the complete layer and entry point. Use an existing private database file opened in `.Writer` mode. Call `initialize(db)` on startup. It creates the application tables and indexes from Smithers trigger migrations 0001–0007 and adds the lease and registration columns if missing. It does not write Effect migration bookkeeping.

The host supplies a trusted timestamp in integer epoch milliseconds. Register each new or changed declaration once. Re-registering increments the revision and preserves the first registration time. Re-enabling a paused trigger sets a resume floor.

```blood
fn install(db: smithers.sqlite.Connection, now: i64)
    needs { smithers.sqlite.Native, std.Unsafe, std.mem.Arena }
    fails { smithers.sqlite.Error, smithers.triggers.TriggerError } {
    smithers.triggers.initialize(db)?
    let _ = smithers.triggers.register(db, smithers.triggers.Trigger {
        id: "weekday", flow_id: "count", input: .Null, enabled: true,
        cron: "30 8 * * mon-fri", timezone: .Some("UTC"),
        overlap: .BufferOne, catch_up: .All, max_catch_up: 3,
    }, now)?
}

fn poll(db: smithers.sqlite.Connection, now: i64, since: Option<i64>)
    -> smithers.triggers.Ticked
    needs { smithers.triggers.Runner, smithers.sqlite.Native, std.Unsafe, std.mem.Arena }
    fails { smithers.sqlite.Error, smithers.triggers.TriggerError } {
    smithers.triggers.tick(db, now, smithers.triggers.TickOptions { since })?
}
```

Pass `.None` for the first poll. Persist the returned `watermark` and supply it as `since` on the next poll. Check `issues` even when a tick returns. Each trigger runs independently. A transient failure stops its catch-up sequence and retains the prior watermark for retry. An unreadable declaration is reported separately so healthy triggers can advance. The durable `last_fired_at` cursor only moves forward. Polls use the later of the supplied watermark, the durable cursor or initial registration, and the resume floor.

### Runner contract

- `start(StartInput)` receives the flow ID, JSON input and stable key, for example `weekday:2026-01-02T08:30:00.000Z`. Authorize the flow and its input. Repeated keys must return the same durable run, including after a lost reply. The host must reject conflicting payloads for an existing key. Run IDs must be nonblank and outside the reserved `trigger-reservation:` prefix.
- `inspect(run_id)` returns `.Active`, `.Completed`, `.Failed`, `.Cancelled` or `.Missing`. Later ticks reconcile recorded starts. A missing run settles as failed.
- `cancel(run_id)` must be safe to retry. A failed supersession restores the predecessor while it is still launched and queues the replacement atomically.
- Report a definitive refusal as `RunnerFailure.Rejected`. A timeout or unavailable host leaves the occurrence retryable. Set and enforce timeouts in the runner. Use a start timeout shorter than the five-minute reservation lease. SQLite never holds a writer transaction across a runner call.

Each claim uses a fresh attempt UUID. The attempt token fences the write of a launch receipt. A process can stop between acceptance and recording the run ID, so idempotency at the runner is required. For integrations using `claim_fire`, `claim_pending`, `restore_pending` and `record_result` directly, keep the returned token. Before launch even a failure needs explicit ownership. After launch a terminal result can name the recorded run or omit its ID. A stale token fails with `.StaleOwner`.

### Calendar and policies

`parse`, `next`, `previous_at_or_before`, `occurrences_between`, `occurrences`, `compute`, `decide` and `lease` are pure. The parser accepts five or six fields, seconds first for six fields. It supports lists, ranges, steps, month and weekday aliases, Sunday 0 or 7 and the Effect wildcard-step rule for the two day fields. The omitted zone, `UTC` and `Etc/UTC` use UTC. Other zones fail explicitly. Intervals are open on the left and closed on the right. Without a limit, over 1,000 occurrences produces `.CatchUpBoundExceeded`.

| Policy | When a boundary arrives |
| --- | --- |
| `.Skip` | Record a skip while an earlier run or reservation is active. |
| `.BufferOne` | Keep only the latest pending occurrence and mark any displaced one skipped. |
| `.Supersede` | Reserve the replacement, then cancel a live predecessor before starting it. |
| `.None` catch-up | Use only a current occurrence within the staleness window, five minutes by default. |
| `.One` or `.All` catch-up | Select the latest or every missed occurrence up to the bound. On overflow the scheduler abandons the backlog and retains the current boundary. |

Use `get` and `inspect` for a declaration and its held work. `history` supports filtering by trigger, run or outcome, with an exclusive newest-first cursor. `prune_fires` retains live, pending and reserved work. The tick attempts a heartbeat each time and prunes on the first tick or when the hour changes. Default retention is 30 days. Keep the host watermark and runner deduplication data long enough for recovery.

## Verification and scope

```sh
blood check --all-errors packages/triggers/src
blood lint packages/triggers/src
blood test --guard --engine native packages/triggers/src
blood test --asan --engine native packages/triggers/src
bun --no-install --no-env-file packages/triggers/test/reference.ts "$SMITHERS_ROOT"
```

The [comparison](test/reference.ts) expects the original Smithers tree at `ab9230be5` with its local dependencies, including Effect 4.1.1. It runs the original calendar, due selection, claim protocol and scheduler. The scheduler uses the upstream TestClock and TestTriggers store, with an offline runner and no Control adapter. The [native tests](src/reference_tests.blood) independently compute the same 168 search pairs and ISO keys, 12 parse errors, 144 due selections, 168 ordered claim decisions and 21 complete scheduler ticks. Pass `--rows` to the comparison to inspect the reference data.

This slice implements serial local polling. The host owns the polling loop, timeouts, credentials and dispatch. It does not implement named-zone daylight saving rules, webhook verification, channel bindings, a Control runner or automatic flow deployment. The SQLite adapter uses a 16 MiB text limit, with room reserved for attempt IDs. Its errors are typed codes and native SQLite failures. Compared with the asynchronous TypeScript worker, it conservatively retains `since` on transient start errors and requires the claim token when failing an unfinished start.
