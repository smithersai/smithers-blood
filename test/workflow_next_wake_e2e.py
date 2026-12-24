"""Compare the hosted wake projection with committed SQLite state and concurrent snapshots."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
safe = 9007199254740991


def clock_ms():
    return time.time_ns() // 1_000_000


with tempfile.TemporaryDirectory(prefix="blood-next-wake-") as tmp:
    state = Path(tmp).resolve() / "state.sqlite"
    anchor = clock_ms()
    with sqlite3.connect(state) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "deferred_store.sql"):
            writer.executescript((fixtures / fixture).read_text())
        for name, status, reason, cancelled in [
            ("pending", "pending", None, None), ("done", "completed", None, None),
            ("failed", "failed", None, None), ("cancelled", "cancelled", None, 0),
            ("event", "suspended", "event", None), ("cancel", "suspended", "quarantine", 0),
            ("quarantine", "suspended", "quarantine", None), ("released", "suspended", "released", None),
            ("deferred", "suspended", "event", None), ("used", "suspended", "event", None),
            ("scheduled", "suspended", "timer", None), ("due", "suspended", "timer", None),
            ("retired", "suspended", "timer", None), ("claimed", "pending", None, 0),
            ("maximum", "pending", None, None), ("snapshot", "suspended", "quarantine", None),
        ]:
            writer.execute("""INSERT INTO flows_runs (run_id,status,created_at_ms,finished_at_ms,state_json,
                cancel_requested_at_ms,waiting_reason) VALUES (?,?,1,?,'{"flowName":"Demo"}',?,?)""",
                           (name, status, anchor if status in {"completed", "failed", "cancelled"} else None,
                            cancelled, reason))
        writer.executemany("""UPDATE flows_runs SET claim_host_id='h',claim_pid=1,claim_nonce='n',claimed_at_ms=?
            WHERE run_id=?""", [(anchor, "claimed"), (safe, "maximum")])
        writer.executemany("""INSERT INTO flows_runs (run_id,status,created_at_ms,started_at_ms,state_json,owner_host_id,
            owner_pid,owner_nonce,heartbeat_at_ms,cancel_requested_at_ms)
            VALUES (?,'running',1,1,'{"flowName":"Demo"}','h',1,'n',?,0)""",
                           [("owned", anchor), ("stale", anchor - 45000)])
        writer.executemany("""INSERT INTO flows_clock_deadlines (flow_name,execution_id,clock_name,deferred_name,due_at_ms,
            completed_at_ms) VALUES ('Demo',?,?,'DurableClock/s',?,?)""", [
                ("scheduled", "first", anchor + 60000, None),
                ("scheduled", "second", anchor + 65000, None),
                ("scheduled", "consumed-clock", anchor - 30, anchor - 10),
                ("due", "past", anchor - 1, None),
                ("retired", "finished", anchor - 2, anchor),
                ("quarantine", "quarantined", anchor - 3, None),
            ])
        writer.executemany("""INSERT INTO flows_deferred_completions (flow_name,execution_id,deferred_name,exit_json,
            completed_at_ms,consumed_at_ms) VALUES ('Demo',?,'WaitFor/review','{"_id":"Exit","_tag":"Success","value":true}',?,?)""",
                           [("deferred", anchor, None), ("used", anchor, anchor), ("quarantine", anchor, None)])

    def wake(run):
        result = subprocess.run([binary, "workflow-next-wake", run, "--state", state, "--json"],
                                capture_output=True, timeout=15)
        assert result.returncode == 0 and not result.stderr, result
        return json.loads(result.stdout)

    assert wake("claimed") == anchor + 30000
    assert wake("owned") == anchor + 30000
    assert wake("maximum") == safe
    assert wake("scheduled") == anchor + 60000
    for name in ("missing", "done", "failed", "cancelled", "event", "used", "retired", "quarantine"):
        assert wake(name) is None, name
    for name in ("pending", "cancel", "released", "deferred", "due", "stale"):
        before = clock_ms()
        assert before <= wake(name) <= clock_ms(), name

    def switch_state():
        # Both committed snapshots yield null. The intermediate combination
        # of suspended status with no quarantine and persisted work would not.
        with sqlite3.connect(state, timeout=10) as db:
            for _ in range(160):
                db.execute("BEGIN IMMEDIATE")
                db.execute("""UPDATE flows_runs SET status='completed',finished_at_ms=?,waiting_reason=NULL
                    WHERE run_id='snapshot'""", (anchor,))
                db.execute("""INSERT INTO flows_clock_deadlines VALUES
                    ('Demo','snapshot','now','DurableClock/now',?,NULL)""", (anchor,))
                db.commit()
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM flows_clock_deadlines WHERE execution_id='snapshot'")
                db.execute("""UPDATE flows_runs SET status='suspended',finished_at_ms=NULL,waiting_reason='quarantine'
                    WHERE run_id='snapshot'""")
                db.commit()
                time.sleep(0.0005)

    with ThreadPoolExecutor(max_workers=1) as pool:
        switching = pool.submit(switch_state)
        assert all(wake("snapshot") is None for _ in range(120))
        switching.result(timeout=12)

print("Hosted wake projection passed claims, leases, completion and clock priorities, and concurrent snapshots.")
