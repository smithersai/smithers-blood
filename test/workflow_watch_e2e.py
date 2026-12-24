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
    assert all(row["status"] == "suspended" for row in (waiting, timer, failing))
    assert call(signal, {"token": failing["waitingToken"], "value": "readable"})["_tag"] == "Completed"
    with sqlite3.connect(db) as sql:
        sql.execute("""UPDATE flows_runs SET state_json = json_set(state_json,'$.bloodWorkflow','incorrect')
            WHERE run_id = 'a-failing'""")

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
            seen = [row for row in records() if row["runId"] == "a-failing"]
            assert seen and all(row["error"] == "plan_changed" for row in seen)
            assert proc.poll() is None

            # Removing the fixture path exercises clean error exit and lets
            # sanitizers check allocations from every completed polling pass.
            db.rename(home / "closed.sqlite")
            assert proc.wait(12) == 1
            final = [json.loads(line) for line in errors.read_text().splitlines()]
            assert final[-1]["error"] == "persistence_failed" and final[-1]["stage"] == "filesystem"
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(3)

print("Workflow watch survived SQLite contention and resumed ready timers and signals without manual re-drive.")
