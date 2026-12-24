"""Wake parked runs from a long-lived process and observe recovery after lock contention."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "watch-fixture"
flow = "WatchFlow"


def run(id_, action, payload):
    return {"runId": id_, "hostId": host, "definition": {"name": flow, "steps": [
        {"node": {"id": id_, "kind": "step", "priority": 0, "dependsOn": []}, "action": action, "input": payload},
    ]}}


def call(args, payload):
    result = subprocess.run(args, input=json.dumps(payload).encode(), capture_output=True, timeout=20)
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def wait_for(predicate, reason, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = predicate()
        if result:
            return result
        time.sleep(0.025)
    raise AssertionError(reason)


with tempfile.TemporaryDirectory(prefix="blood-workflow-watch-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / fixture).read_text())
    workflow = [binary, "workflow-example", db, observations]
    signal = [binary, "deferred", "signal", "--state", db, "--json"]
    watch = [binary, "workflow-watch", db, observations]
    bad_config = subprocess.run(watch, input=b'{"hostId":"watch","pollMillis":49}', capture_output=True, timeout=10)
    assert bad_config.returncode == 1 and json.loads(bad_config.stderr)["error"] == "invalid_input"

    waiting = call(workflow, run("b-event", "system/wait-for", {"name": "confirm"}))
    timer = call(workflow, run("c-timer", "system/sleep", {"millis": 250}))
    failing = call(workflow, run("a-failing", "system/wait-for", {"name": "reject"}))
    transient = call(workflow, run("d-transient", "system/wait-for", {"name": "retry"}))
    permanent = {"e-invalid": ("invalid-result", "invalid_result"),
                 "f-oversized": ("oversized-result", "output_limit")}
    for run_id, (action, _) in permanent.items():
        waiting_run = run(run_id, "system/wait-for", {"name": run_id})
        waiting_run["definition"]["steps"].append({
            "node": {"id": "producer", "kind": "step", "priority": 0, "dependsOn": [run_id]},
            "action": action, "input": None,
        })
        parked = call(workflow, waiting_run)
        assert parked["status"] == "suspended"
        assert call(signal, {"token": parked["waitingToken"], "value": True})["_tag"] == "Completed"
    assert call(signal, {"token": transient["waitingToken"], "value": 17})["_tag"] == "Completed"
    assert all(row["status"] == "suspended" for row in (waiting, timer, failing))
    assert call(signal, {"token": failing["waitingToken"], "value": "readable"})["_tag"] == "Completed"
    with sqlite3.connect(db) as sql:
        sql.execute("""UPDATE flows_runs SET state_json = json_set(state_json,'$.bloodWorkflow','incorrect')
            WHERE run_id = 'a-failing'""")
        sql.execute("""CREATE TRIGGER fail_transient BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'd-transient' AND NEW.event_type = 'flows.engine.deferred-consumed'
            BEGIN SELECT RAISE(ABORT, 'transient consumption fault'); END""")

    log, errors = home / "out.log", home / "errors.log"

    def records():
        output = log.read_text()
        lines = output.split("\n")
        return [run for line in lines[:-1] if line for run in json.loads(line)["runs"]]

    def stable_statuses():
        with sqlite3.connect(db) as sql:
            return dict(sql.execute("SELECT run_id,status FROM flows_runs"))

    # Hold a database-wide reader conflict through the first inventory tick.
    with log.open("wb") as out, errors.open("wb") as err, sqlite3.connect(db) as blocker:
        blocker.execute("BEGIN EXCLUSIVE")
        proc = subprocess.Popen(watch, stdin=subprocess.PIPE, stdout=out, stderr=err)
        try:
            proc.stdin.write(b'{"hostId":"watch-fixture","pollMillis":50,"limit":1}')
            proc.stdin.close()

            def saw_busy():
                text = errors.read_text()
                if "\n" not in text:
                    return False
                return (text, proc.poll())

            captured, exited = wait_for(saw_busy, "watcher did not report transient SQLite contention")
            assert exited is None, captured
            busy = json.loads(captured.splitlines()[0])
            assert busy["error"] == "persistence_failed" and busy["sqliteCode"] == 5
            blocker.commit()

            # The bad candidate sorts first. Later pages still run, and an
            # event delivered after the watcher starts wakes without a command
            # that names the execution.
            assert call(signal, {"token": waiting["waitingToken"], "value": "external-event"})["_tag"] == "Completed"
            wait_for(lambda: all(stable_statuses().get(name) == "completed" for name in ("b-event", "c-timer")),
                     "watch did not dispatch the deferred and clock")
            wait_for(lambda: {row["runId"] for row in records() if row.get("status") == "completed"} == {"b-event", "c-timer"},
                     "watch did not report both resumed runs")
            wait_for(lambda: any(row["runId"] == "d-transient" and row.get("error") == "persistence_failed"
                                 for row in records()),
                     "watch did not report the transient consumption error")
            def clear_transient_when_released():
                # Check the state and remove the fault under the same writer
                # lock. A retry may be between its claim and lease release.
                with sqlite3.connect(db) as sql:
                    sql.execute("BEGIN IMMEDIATE")
                    state = sql.execute("""SELECT status,waiting_reason,owner_pid FROM flows_runs
                        WHERE run_id = 'd-transient'""").fetchone()
                    if state != ("suspended", "released", None):
                        return False
                    sql.execute("DROP TRIGGER fail_transient")
                    return True

            wait_for(clear_transient_when_released, "watch did not release the run after its failed drive")
            wait_for(lambda: any(row["runId"] == "d-transient" and row.get("status") == "completed"
                                 for row in records()),
                     "the same watcher did not re-drive its released run")
            for run_id, (_, expected) in permanent.items():
                wait_for(lambda: any(row["runId"] == run_id and row.get("error") == expected for row in records()),
                         f"watch did not report {expected} for {run_id}")
            with sqlite3.connect(db) as sql:
                for run_id in permanent:
                    assert sql.execute("""SELECT status,waiting_reason,owner_pid,claim_pid,waiting_token
                        FROM flows_runs WHERE run_id = ?""", (run_id,)).fetchone() == (
                            "suspended", "quarantine", None, None, None)
            ready = call([binary, "workflow-ready", "--state", db, "--json"], {"limit": 200})
            assert not set(permanent).intersection(row["runId"] for row in ready["runs"])
            seen = [row for row in records() if row["runId"] == "a-failing"]
            assert seen and all(row["error"] == "plan_changed" for row in seen)
            assert proc.poll() is None

            # If both the drive and its lease release fail, the watcher must
            # exit. This ensures the retained owner PID becomes recoverable.
            fatal = call(workflow, run("z-fatal", "system/wait-for", {"name": "fatal"}))
            with sqlite3.connect(db) as sql:
                sql.execute("""CREATE TRIGGER fail_fatal_drive BEFORE INSERT ON flows_journal_events
                    WHEN NEW.run_id = 'z-fatal' AND NEW.event_type = 'flows.engine.deferred-consumed'
                    BEGIN SELECT RAISE(ABORT, 'drive failure'); END""")
                sql.execute("""CREATE TRIGGER fail_fatal_release BEFORE UPDATE ON flows_runs
                    WHEN NEW.run_id = 'z-fatal' AND NEW.waiting_reason = 'released'
                    BEGIN SELECT RAISE(ABORT, 'lease release failure'); END""")
            assert call(signal, {"token": fatal["waitingToken"], "value": True})["_tag"] == "Completed"
            assert proc.wait(12) == 1
            assert any(row["runId"] == "z-fatal" and row.get("error") == "cleanup_failed" for row in records())
            with sqlite3.connect(db) as sql:
                assert sql.execute("SELECT status,owner_pid FROM flows_runs WHERE run_id = 'z-fatal'").fetchone() == ("running", proc.pid)
            final = [json.loads(line) for line in errors.read_text().splitlines()]
            assert final[-1]["error"] == "persistence_failed" and final[-1]["stage"] == "execute"
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(3)

print("Workflow watch recovered from SQLite contention, re-drove released work, and exited after a lease cleanup failure.")
