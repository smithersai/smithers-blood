"""Verify that native child admission and its lineage record commit together."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
spawn_type = "flows.time-travel.effect-boundary"


def call(args, value=None, *, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(value).encode() if value is not None else None,
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr.startswith(error.encode()), result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def step(id_, action, input_=None, needs=()):
    return {"node": {"id": id_, "kind": "step", "dependsOn": list(needs), "priority": 0},
            "action": action, "input": input_}


child = {"definition": {"name": "Child/雪", "steps": [step("output", "system/succeed", "artifact")]}, "payload": None}
source = step("prepare", "echo-input", "replayable output")
spawn = step("child", "system/child", child, ("prepare",))


def parent(run, steps):
    return {"runId": run, "hostId": "spawn-lineage", "definition": {"name": "SpawnParent", "steps": steps}}


with tempfile.TemporaryDirectory(prefix="blood-spawn-lineage-") as directory:
    root = Path(directory)
    db = root / "state.sqlite"
    call(["database", "migrate", "--state", db, "--json", "--time-travel"])
    drive = ["workflow-example", db, root]

    def query(sql, *params):
        with sqlite3.connect(db) as connection:
            return connection.execute(sql, params).fetchall()

    def descendants(run, seq):
        return call(["time-travel", "descendants", "--state", db, "--json"],
                    {"runId": run, "frame": {"lineageId": "requested", "seq": seq}})

    def spawn_rows(run):
        return query("""SELECT seq,payload_json,meta_json FROM flows_journal_events
               WHERE run_id=? AND event_type=? ORDER BY seq""", run, spawn_type)

    parked = call(drive, parent("parent", [source, spawn]))
    child_id = parked["waitingToken"]
    assert parked["status"] == "suspended"
    [(seq, raw, meta)] = spawn_rows("parent")
    record = json.loads(raw)["effect"]
    assert record == {
        "id": f"parent:spawn:{child_id}", "kind": "flows/engine-store/child-spawn", "tier": "irreversible",
        "status": "succeeded", "runId": "parent", "lineageId": 'smithers-journal-lineage/v1:["parent"]',
        "attempt": 1, "durableBoundary": True, "providerStream": False,
        "output": {"childRunId": child_id, "flowName": child["definition"]["name"], "attached": False},
    }
    assert json.loads(meta)["timeTravel"]["effectId"] == record["id"]
    assert seq > 0 and descendants("parent", seq - 1) == {
        "attached": [], "detached": [{"parentRunId": "parent", "parentSeq": seq, "childRunId": child_id,
                                      "kind": "child", "attached": False}],
    }
    assert descendants("parent", seq) == {"attached": [], "detached": []}
    assert call(drive, {"runId": "parent", "hostId": "spawn-lineage"})["waitingToken"] == child_id
    assert call(drive, {"runId": child_id, "hostId": "spawn-lineage"})["status"] == "completed"
    assert call(drive, {"runId": "parent", "hostId": "spawn-lineage"})["status"] == "completed"
    assert len(spawn_rows("parent")) == 1

    # Fail the final lineage write, after the child row and receipt have
    # been staged. The same transaction must roll them back.
    with sqlite3.connect(db) as connection:
        connection.executescript("""
          CREATE TRIGGER reject_spawn BEFORE INSERT ON flows_journal_events
          WHEN NEW.run_id='rollback' AND NEW.event_type='flows.time-travel.effect-boundary'
          BEGIN SELECT RAISE(ABORT,'fixture rejects spawn record'); END;
        """)
    call(drive, parent("rollback", [source, spawn]), error="persistence_failed")
    assert spawn_rows("rollback") == []
    assert query("SELECT run_id FROM flows_runs WHERE parent_run_id='rollback'") == []
    assert query("SELECT child_id FROM flows_blood_child_receipts WHERE parent_id='rollback'") == []
    assert query("SELECT owner_pid FROM flows_runs WHERE run_id='rollback'") == [(None,)]
    with sqlite3.connect(db) as connection:
        connection.execute("DROP TRIGGER reject_spawn")
    reentered = call(drive, {"runId": "rollback", "hostId": "spawn-lineage"})
    assert reentered["status"] == "suspended" and len(spawn_rows("rollback")) == 1

    race = step("race", "system/race", {"mode": "race", "members": [{"name": "a", "child": child},
                                                                    {"name": "b", "child": child}]}, ("prepare",))
    started = call(drive, parent("race", [source, race]))
    assert started["status"] == "suspended"
    events = spawn_rows("race")
    child_ids = {json.loads(raw)["effect"]["output"]["childRunId"] for _, raw, _ in events}
    assert len(events) == len(child_ids) == 2
    expected = set(id_ for (id_,) in query("SELECT run_id FROM flows_runs WHERE parent_run_id='race'"))
    assert child_ids == expected
    assert {e["childRunId"] for e in descendants("race", events[0][0] - 1)["detached"]} == expected
    assert call(drive, {"runId": "race", "hostId": "spawn-lineage"})["waitingToken"] == started["waitingToken"]
    assert len(spawn_rows("race")) == 2

print("Native child and race admission published compatible lineage once and rolled back on a journal failure.")
