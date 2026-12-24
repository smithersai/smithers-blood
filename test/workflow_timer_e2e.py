"""Drive native Sleep across cold restarts and inspect its durable clock evidence."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "timer-workflow"
flow = "Sleep雪"


def now():
    return time.time_ns() // 1_000_000


def step(id_, action, data, depends=()):
    return {"node": {"id": id_, "kind": "step", "priority": 0, "dependsOn": list(depends)},
            "action": action, "input": data}


def sleep_step(id_, data, depends=()):
    return step(id_, "system/sleep", data, depends)


def request(run, steps):
    return {"runId": run, "hostId": host, "definition": {"name": flow, "steps": steps}}


def call(args, payload=None, error=None):
    result = subprocess.run(args, input=None if payload is None else json.dumps(payload).encode(),
                            capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert result.stderr.decode().strip().startswith(error), result
        return
    assert result.returncode == 0 and result.stderr == b"", result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-workflow-clock-") as tmp:
    home = Path(tmp).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as writer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            writer.executescript((fixtures / fixture).read_text())
    workflow = [binary, "workflow-example", db, observations]

    def resume(run, **extra):
        return call(workflow, {"runId": run, "hostId": host, **extra})

    def rows(run):
        with sqlite3.connect(db) as sql:
            return sql.execute("""SELECT clock_name, deferred_name, due_at_ms, completed_at_ms
                FROM flows_clock_deadlines WHERE execution_id = ? ORDER BY due_at_ms, clock_name""", (run,)).fetchall()

    def facts(run):
        with sqlite3.connect(db) as sql:
            return [(kind, json.loads(body)) for kind, body in sql.execute("""SELECT event_type, payload_json
                FROM flows_journal_events WHERE run_id = ? AND (event_type LIKE 'flows.engine.clock-%'
                OR event_type LIKE 'flows.engine.deferred-%') ORDER BY seq""", (run,))]

    for bad, data in [
        ("missing_deadline", {}),
        ("ambiguous_deadline", {"millis": 1, "until": 1}),
        ("invalid_deadline", {"millis": -0.25}),
        ("invalid_deadline", {"until": 9007199254740992}),
        ("invalid_deadline", {"until": "tomorrow"}),
    ]:
        call(workflow, request(bad, [sleep_step("wait", data)]), error=f"sleep_request_invalid {bad}")

    immediate = call(workflow, request("immediate", [
        sleep_step("now", {"until": -1.25}),
        sleep_step("zero", {"millis": 0}, ("now",)),
    ]))
    assert immediate == {"status": "completed", "outputs": [{"id": "now", "value": None}, {"id": "zero", "value": None}]}
    assert not rows("immediate") and not facts("immediate")
    too_far = call(workflow, request("addition-overflow", [sleep_step("wait", {"millis": 9007199254740991})]))
    assert too_far["status"] == "failed" and too_far["cause"]["code"] == "invalid_deadline"
    assert not rows("addition-overflow")

    until = now() + 3500
    scheduled = call(workflow, request("absolute", [
        sleep_step("timer", {"until": until - 0.5}),
        step("release", "summarize", None, ("timer",)),
    ]))
    assert scheduled == {"status": "suspended", "outputs": [], "wakeAt": until}
    assert resume("absolute") == scheduled
    [(name, deferred, due, completed)] = rows("absolute")
    assert name.startswith("Sleep/") and deferred == "DurableClock/" + name and due == until and completed is None
    assert facts("absolute") == [("flows.engine.clock-scheduled",
        {"flowName": flow, "executionId": "absolute", "clockName": name, "deferredName": deferred, "dueAtMs": until})]
    with sqlite3.connect(db) as sql:
        wait = sql.execute("""SELECT status, owner_pid, waiting_reason, waiting_wake_at_ms, waiting_token
            FROM flows_runs WHERE run_id = 'absolute'""").fetchone()
        assert wait[:4] == ("suspended", None, "timer", until)
        assert sql.execute("SELECT count(*) FROM flows_consensus_leases").fetchone() == (0,)
    signal = [binary, "deferred", "signal", "--state", db, "--json"]
    assert call(signal, {"token": wait[-1], "value": "too early"}) == {"_tag": "NotWaiting"}

    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER refuse_clock_fire BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'absolute' AND NEW.event_type = 'flows.engine.clock-completed'
            BEGIN SELECT RAISE(ABORT, 'clock completion journal fault'); END""")
    while now() < until:
        time.sleep(0.025)
    call(workflow, {"runId": "absolute", "hostId": host}, error="persistence_failed journal")
    assert len(facts("absolute")) == 1 and rows("absolute")[0][3] is None
    read_deferred = [binary, "deferred", "get", "--state", db, "--json"]
    assert call(read_deferred, {"token": wait[-1]}) is None
    with sqlite3.connect(db) as sql:
        owner = dict(zip(("hostId", "pid", "nonce"), sql.execute("""SELECT owner_host_id, owner_pid, owner_nonce
            FROM flows_runs WHERE run_id = 'absolute'""").fetchone()))
        sql.execute("DROP TRIGGER refuse_clock_fire")
    completed_run = resume("absolute", evidence={
        "expectedOwner": owner, "checkedAtMs": now(), "kind": "same-host-pid-dead",
    })
    assert completed_run == {"status": "completed", "outputs": [
        {"id": "timer", "value": None}, {"id": "release", "value": [{"id": "timer", "value": None}]}]}
    assert resume("absolute") == completed_run
    fired = rows("absolute")[0][3]
    assert fired >= until
    results = facts("absolute")
    assert [item[0] for item in results] == [
        "flows.engine.clock-scheduled", "flows.engine.deferred-completed",
        "flows.engine.clock-completed", "flows.engine.deferred-consumed",
    ]
    assert results[2][1]["completedAtMs"] == fired and results[3][1]["consumedAtMs"] >= fired
    read = call(read_deferred, {"token": wait[-1]})
    assert read["exit"] == {"_id": "Exit", "_tag": "Success"}
    assert read["metadata"] == {"clockName": name, "dueAtMs": until, "completedAtMs": fired}

    # A re-drive while a relative timer is pending retains the first due time.
    relative = call(workflow, request("relative", [sleep_step("timer", {"millis": 30_000.125})]))
    assert relative["status"] == "suspended"
    assert resume("relative") == relative
    [(name, _, due, completed)] = rows("relative")
    assert due == relative["wakeAt"] and completed is None
    cancel = call([binary, "runs", "cancel", "relative", "--state", db, "--json"])
    assert cancel["_tag"] == "CancelRequested"
    assert resume("relative")["status"] == "cancelled"
    assert [f[0] for f in facts("relative")] == ["flows.engine.clock-scheduled", "flows.engine.clock-completed"]
    assert now() < due and rows("relative")[0][3] < due
    assert len({row[0] for row in rows("absolute") + rows("relative")}) == 2

    # Two nodes with identical durations still own two independently armed clocks.
    def await_cutoff(value):
        while now() < value:
            time.sleep(0.01)

    first = call(workflow, request("pair", [
        sleep_step("one", {"millis": 125}), sleep_step("two", {"millis": 125}, ("one",)),
    ]))
    assert first["status"] == "suspended"
    await_cutoff(first["wakeAt"])
    second = resume("pair")
    assert second["status"] == "suspended" and second["wakeAt"] >= first["wakeAt"] + 125
    await_cutoff(second["wakeAt"])
    assert resume("pair")["status"] == "completed"
    assert len({row[0] for row in rows("pair")}) == 2

    # Schedule durability cannot cross a failed journal insert.
    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER refuse_clock_schedule BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'fault' AND NEW.event_type = 'flows.engine.clock-scheduled'
            BEGIN SELECT RAISE(ABORT, 'clock journal fault'); END""")
    call(workflow, request("fault", [sleep_step("timer", {"millis": 30_000})]), error="persistence_failed journal")
    with sqlite3.connect(db) as sql:
        persisted = sql.execute("""SELECT status, waiting_reason, owner_host_id, owner_pid, owner_nonce
            FROM flows_runs WHERE run_id = 'fault'""").fetchone()
        assert persisted[:2] == ("running", None)
        owner = dict(zip(("hostId", "pid", "nonce"), persisted[2:]))
        sql.execute("DROP TRIGGER refuse_clock_schedule")
    assert not rows("fault") and not facts("fault")
    recovered = resume("fault", evidence={"expectedOwner": owner, "checkedAtMs": now(), "kind": "same-host-pid-dead"})
    assert recovered["status"] == "suspended" and len(facts("fault")) == 1

print("Workflow timers passed fractional and immediate deadlines, cold re-drive, durable firing, cancellation, and schedule and firing rollback.")
