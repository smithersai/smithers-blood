"""Enumerate exact durable wake candidates and drive them through the normal host."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "workflow-drain-fixture"
flow = "WakeInventory"


def now():
    return time.time_ns() // 1_000_000


def step(id_, action, payload):
    return {"node": {"id": id_, "kind": "step", "priority": 0, "dependsOn": []}, "action": action, "input": payload}


def run(id_, action, payload):
    return {"runId": id_, "hostId": host, "definition": {"name": flow, "steps": [step(id_, action, payload)]}}


def call(args, payload=None, error=None):
    result = subprocess.run(args, input=None if payload is None else json.dumps(payload).encode(),
                            capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr)["error"] == error, result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-workflow-wake-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / fixture).read_text())
    workflow = [binary, "workflow-example", db, observations]
    signal = [binary, "deferred", "signal", "--state", db, "--json"]
    ready = [binary, "workflow-ready", "--state", db, "--json"]
    drain = [binary, "workflow-drain", db, observations]
    call(ready, {"limit": 0}, "invalid_input")
    call(ready, {"limit": 201}, "invalid_input")
    call(drain, {"hostId": ""}, "invalid_input")
    assert call(ready, {}) == {"runs": [], "scanned": 0}

    blocked = call(workflow, run("a-blocked", "system/wait-for", {"name": "review"}))
    event = call(workflow, run("b-ready", "system/wait-for", {"name": "release"}))
    clock = call(workflow, run("c-timer", "system/sleep", {"millis": 200.25}))
    call(workflow, run("d-cancel", "system/wait-for", {"name": "cancel"}))
    broken = call(workflow, run("e-invalid-plan", "system/wait-for", {"name": "broken"}))
    later = call(workflow, run("f-healthy", "system/wait-for", {"name": "continue"}))
    event_waits = [(event["waitingToken"], "deployed"), (broken["waitingToken"], 0), (later["waitingToken"], None)]
    for token, value in event_waits:
        assert call(signal, {"token": token, "value": value})["_tag"] == "Completed"
    assert call([binary, "runs", "cancel", "d-cancel", "--state", db, "--json"])["_tag"] == "CancelRequested"
    with sqlite3.connect(db) as sql:
        sql.execute("""INSERT INTO flows_deferred_completions
            (flow_name, execution_id, deferred_name, exit_json, completed_at_ms)
            VALUES (?, 'a-blocked', 'WaitFor/other', '{"_id":"Exit","_tag":"Success","value":0}', 1)""", (flow,))
        sql.execute("UPDATE flows_runs SET state_json = json_set(state_json,'$.bloodWorkflow','wrong') WHERE run_id = 'e-invalid-plan'")
        sql.execute("""INSERT INTO flows_runs (run_id, status, created_at_ms, state_json)
            VALUES ('external-js', 'pending', 0, '{"flowName":"Other"}')""")
        sql.execute("""INSERT INTO flows_runs (run_id, status, created_at_ms, state_json)
            VALUES ('z-pending', 'pending', 0, '{}')""")
        sql.execute("""INSERT INTO flows_runs (run_id, status, created_at_ms, state_json)
            VALUES ('y-race', 'pending', 0, '{}')""")

    # Create two real Blood plans, then use the exact submitted state to
    # represent a process that exited after durable admission but before claim.
    for id_ in ("z-pending", "y-race"):
        with sqlite3.connect(db) as sql:
            sql.execute("DELETE FROM flows_runs WHERE run_id = ?", (id_,))
        call(workflow, run(id_, "system/wait-for", {"name": "pending"}))
        with sqlite3.connect(db) as sql:
            sql.execute("""UPDATE flows_runs SET status = 'pending', waiting_reason = NULL, waiting_token = NULL
                WHERE run_id = ?""", (id_,))

    while now() < clock["wakeAt"]:
        time.sleep(0.025)

    page = call(ready, {"limit": 1})
    assert page == {"runs": [], "scanned": 1, "next": "a-blocked"}
    page = call(ready, {"limit": 2, "after": page["next"]})
    assert page == {"runs": [{"runId": "b-ready", "reason": "event"}, {"runId": "c-timer", "reason": "timer"}],
                    "scanned": 2, "next": "c-timer"}
    inventory = {item["runId"]: item["reason"] for item in call(ready, {})["runs"]}
    assert inventory == {"b-ready": "event", "c-timer": "timer", "d-cancel": "cancel",
                         "e-invalid-plan": "event", "f-healthy": "event", "y-race": "pending", "z-pending": "pending"}

    drained = call(drain, {"hostId": host, "limit": 6})
    assert drained == {"runs": [
        {"runId": "b-ready", "reason": "event", "status": "completed"},
        {"runId": "c-timer", "reason": "timer", "status": "completed"},
        {"runId": "d-cancel", "reason": "cancel", "status": "cancelled"},
        {"runId": "e-invalid-plan", "reason": "event", "error": "plan_changed"},
        {"runId": "f-healthy", "reason": "event", "status": "completed"},
    ], "scanned": 6, "next": "f-healthy"}
    end = call(drain, {"hostId": host, "after": drained["next"]})
    assert end == {"runs": [
        {"runId": "y-race", "reason": "pending", "status": "suspended"},
        {"runId": "z-pending", "reason": "pending", "status": "suspended"},
    ], "scanned": 2}

    with sqlite3.connect(db) as sql:
        state, token = sql.execute("SELECT status,waiting_token FROM flows_runs WHERE run_id = 'a-blocked'").fetchone()
        assert (state, token) == ("suspended", blocked["waitingToken"])
        winner = sql.execute("SELECT waiting_token FROM flows_runs WHERE run_id = 'y-race'").fetchone()[0]
    assert call(signal, {"token": winner, "value": "raced"})["_tag"] == "Completed"
    with ThreadPoolExecutor(max_workers=2) as pool:
        sweep = {"hostId": host, "after": "x-before-race"}
        replies = list(pool.map(lambda _: call(drain, sweep), range(2)))
    assert any(any(row.get("status") == "completed" for row in result["runs"]) for result in replies)
    with sqlite3.connect(db) as sql:
        assert sql.execute("""SELECT count(*) FROM flows_journal_events WHERE run_id = 'y-race'
            AND event_type = 'flows.engine.deferred-consumed'""").fetchone() == (1,)
    assert call(ready, {"after": "x-before-race"}) == {"runs": [], "scanned": 0}

    fatal = call(workflow, run("zz-cleanup", "system/wait-for", {"name": "fatal"}))
    later = call(workflow, run("zzz-next", "system/wait-for", {"name": "later"}))
    for waiting in (fatal, later):
        assert call(signal, {"token": waiting["waitingToken"], "value": True})["_tag"] == "Completed"
    with sqlite3.connect(db) as sql:
        sql.executescript("""
            CREATE TRIGGER fail_drain_drive BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'zz-cleanup' AND NEW.event_type = 'flows.engine.deferred-consumed'
            BEGIN SELECT RAISE(ABORT, 'drive failure'); END;
            CREATE TRIGGER fail_drain_cleanup BEFORE UPDATE ON flows_runs
            WHEN NEW.run_id = 'zz-cleanup' AND NEW.waiting_reason = 'released'
            BEGIN SELECT RAISE(ABORT, 'lease release failure'); END;
        """)
    with subprocess.Popen(drain, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        stdout, stderr = proc.communicate(json.dumps({"hostId": host, "after": "z-pending"}).encode(), timeout=20)
        assert proc.returncode == 1, (stdout, stderr)
        report = json.loads(stdout)
        assert report["scanned"] == 2 and report["next"] == "zz-cleanup"
        assert len(report["runs"]) == 1 and report["runs"][0]["error"] == "cleanup_failed"
        error = json.loads(stderr)
        assert error["error"] == "persistence_failed" and error["stage"] == "execute"
        with sqlite3.connect(db) as sql:
            assert sql.execute("""SELECT status, owner_pid FROM flows_runs
                WHERE run_id IN ('zz-cleanup', 'zzz-next') ORDER BY run_id""").fetchall() == [
                ("running", proc.pid), ("suspended", None),
            ]
    assert call(drain, {"hostId": host, "after": report["next"]}) == {
        "runs": [{"runId": "zzz-next", "reason": "event", "status": "completed"}], "scanned": 1,
    }

    # Versioned build actions contribute to bloodWorkflow but not the
    # invocation key. Model a prior binary's admission. Verify the exact
    # current key before changing only the version in its plan material.
    def version_key(saved, version):
        material = {"kind": "blood-workflow/v1", "definition": saved["definition"],
                    "declarations": [{"version": version, "replayable": True},
                                     {"version": "1", "replayable": True}]}
        encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode()
        return "key1_" + hashlib.sha256(encoded).hexdigest()

    versioned = run("zzzz-version", "count-lines", "a\nb")
    gate = step("gate", "system/wait-for", {"name": "v1"})
    gate["node"]["dependsOn"] = ["zzzz-version"]
    versioned["definition"]["steps"].append(gate)
    before = call(workflow, versioned)
    assert before["status"] == "suspended" and before["outputs"] == [{"id": "zzzz-version", "value": 2}]
    with sqlite3.connect(db) as sql:
        stored = json.loads(sql.execute("SELECT state_json FROM flows_runs WHERE run_id='zzzz-version'").fetchone()[0])
        assert stored["bloodWorkflow"] == version_key(stored, "1"), stored
        old_key = version_key(stored, "0")
        sql.execute("UPDATE flows_runs SET state_json=json_set(state_json,'$.bloodWorkflow',?) WHERE run_id='zzzz-version'",
                    (old_key,))
    resume = {"runId": "zzzz-version", "hostId": host}
    for forbidden in [resume, versioned]:
        proc = subprocess.run(workflow, input=json.dumps(forbidden).encode(), capture_output=True, timeout=20)
        assert (proc.returncode, proc.stdout, proc.stderr) == (1, b"", b"plan_changed\n"), proc
    request = call([binary, "runs", "cancel", "zzzz-version", "--state", db, "--json"])
    assert request["_tag"] == "CancelRequested"
    # An explicit submission still requires the registered action versions.
    proc = subprocess.run(workflow, input=json.dumps(versioned).encode(), capture_output=True, timeout=20)
    assert (proc.returncode, proc.stdout, proc.stderr) == (1, b"", b"plan_changed\n"), proc
    page = {"hostId": host, "after": "zzz-next"}
    result = call(drain, page)
    assert result == {"runs": [{"runId": "zzzz-version", "reason": "cancel", "status": "cancelled"}],
                      "scanned": 1}, result
    assert call(workflow, resume) == {"status": "cancelled", "outputs": before["outputs"]}
    assert call(drain, page) == {"runs": [], "scanned": 0}
    with sqlite3.connect(db) as sql:
        row = sql.execute("""SELECT json_extract(state_json, '$.bloodWorkflow'), status, waiting_reason,
                              owner_pid, cancel_requested_at_ms FROM flows_runs WHERE run_id = 'zzzz-version'""").fetchone()
        assert row[:4] == (old_key, "cancelled", None, None) and row[4] is not None, row
        assert sql.execute("SELECT state,attempt FROM flows_attempts WHERE run_id='zzzz-version'").fetchall() == [
            ("succeeded", 1),
        ]

print("Workflow drain handled cursor gaps, concurrent claims, waits, cancellation, and fatal lease cleanup.")
