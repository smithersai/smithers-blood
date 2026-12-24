"""Read native workflow history after admission, settlement, and injected failures."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def invoke(args, body=None, *, failure=False):
    result = subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                            capture_output=True, timeout=30)
    if failure:
        assert result.returncode == 1 and not result.stdout, result
        return json.loads(result.stderr) if result.stderr.startswith(b"{") else {"error": result.stderr.decode().strip()}
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def design(name, value):
    return {"name": name, "steps": [{"node": {"id": "first", "kind": "step", "dependsOn": [],
                                              "priority": 0}, "action": "echo-input", "input": value}]}


def events(sql, name):
    result = sql.execute("""SELECT seq,payload_json,meta_json FROM flows_journal_events
      WHERE run_id=? AND event_type='flows.engine.run-decision' ORDER BY seq""", (name,)).fetchall()
    return [(seq, json.loads(payload), json.loads(meta)) for seq, payload, meta in result]


with tempfile.TemporaryDirectory(prefix="blood-workflow-state-history-") as directory:
    home = Path(directory)
    state = home / "engine.sqlite"
    observations = home / "observations"
    observations.mkdir()
    invoke(["database", "migrate", "--state", state, "--json", "--time-travel"])
    submit = ["workflow-submit", state, observations]
    drive = ["workflow-example", state, observations]

    def at(name, seq):
        return invoke(["time-travel", "state-at", "--state", state, "--json"],
                      {"runId": name, "frame": {"lineageId": name, "seq": seq}})

    request = {"runId": "native-history", "definition": design("Hist", {"public": [1, None]})}
    assert invoke(submit, request)["status"] == "pending"
    assert invoke(submit, request)["status"] == "pending"
    with sqlite3.connect(state) as sql:
        row = sql.execute("SELECT state_json FROM flows_runs WHERE run_id='native-history'").fetchone()
        initial = json.loads(row[0])
        assert events(sql, request["runId"]) == [(0, {"decision": "created", "status": "pending", "state": initial},
                                                    {"lineageId": request["runId"]})]
    assert at(request["runId"], 0) == {"state": initial}
    final = invoke(drive, {**request, "hostId": "fixture"})
    assert final["status"] == "completed"
    with sqlite3.connect(state) as sql:
        first, second = events(sql, request["runId"])
        settled = json.loads(sql.execute("SELECT state_json FROM flows_runs WHERE run_id='native-history'").fetchone()[0])
        assert first[1]["state"] == initial
        assert second[0] > first[0] and second[1] == {"decision": "transitioned", "status": "completed", "state": settled}
    assert at(request["runId"], second[0]) == {"state": settled}
    assert at(request["runId"], second[0] - 1) == {"state": initial}

    blocked = {**request, "runId": "rollback-admission"}
    with sqlite3.connect(state) as sql:
        sql.execute("""CREATE TRIGGER reject_state_fact BEFORE INSERT ON flows_journal_events
          WHEN NEW.run_id LIKE 'rollback-%' AND NEW.event_type='flows.engine.run-decision'
          BEGIN SELECT RAISE(ABORT,'test: state evidence rejected'); END""")
    assert invoke(submit, blocked, failure=True)["error"] == "persistence_failed"
    with sqlite3.connect(state) as sql:
        assert sql.execute("SELECT run_id FROM flows_runs WHERE run_id='rollback-admission'").fetchone() is None
        assert events(sql, blocked["runId"]) == []
        sql.execute("DROP TRIGGER reject_state_fact")
    blocked = {**request, "runId": "rollback-settlement"}
    assert invoke(submit, blocked)["status"] == "pending"
    with sqlite3.connect(state) as sql:
        sql.execute("""CREATE TRIGGER reject_end_fact BEFORE INSERT ON flows_journal_events
          WHEN NEW.run_id='rollback-settlement' AND NEW.event_type='flows.engine.run-decision'
          BEGIN SELECT RAISE(ABORT,'test: state evidence rejected'); END""")
    invoke(drive, {**blocked, "hostId": "fixture"}, failure=True)
    with sqlite3.connect(state) as sql:
        assert sql.execute("SELECT status FROM flows_runs WHERE run_id='rollback-settlement'").fetchone()[0] != "completed"
        recorded = events(sql, blocked["runId"])
        assert len(recorded) == 1 and "result" not in recorded[0][1]["state"]
        sql.execute("DROP TRIGGER reject_end_fact")
    assert invoke(drive, {**blocked, "hostId": "fixture"})["status"] == "completed"

    hidden = {"runId": "masked", "definition": design("Hidden", {"password": "fixture-dummy"})}
    assert invoke(submit, hidden)["status"] == "pending"
    assert at(hidden["runId"], 0) == {"state": None}
    with sqlite3.connect(state) as sql:
        assert events(sql, hidden["runId"]) == [(0, {"decision": "created", "status": "pending", "state": None,
                                                      "stateUnavailable": "redacted"}, {"lineageId": "masked"})]
        assert sql.execute("SELECT state_json FROM flows_runs WHERE run_id='masked'").fetchone()[0].count("fixture-dummy") == 1

    child = {"runId": "native-parent", "hostId": "fixture", "definition": {"name": "Parent", "steps": [
        {"node": {"id": "child", "kind": "step", "dependsOn": [], "priority": 0}, "action": "system/child",
         "input": {"payload": None, "definition": design("Child", "from parent")}},
    ]}}
    parked = invoke(drive, child)
    assert parked["status"] == "suspended"
    child_id = parked["waitingToken"]
    child_history = at(child_id, 0)
    assert child_history["state"]["flowName"] == "Child"
    assert child_history["state"]["definition"] == design("Child", "from parent")

print("Verified native admission, settlement, and child state history, with atomic rollback and redaction.")
