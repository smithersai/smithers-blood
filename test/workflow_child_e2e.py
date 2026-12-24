"""Exercise nested native workflows, durable suspension and child cancellation."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "child-boundary-host"


def step(label, action, payload, needs=()):
    return {"node": {"id": label, "kind": "step", "dependsOn": list(needs), "priority": 0},
            "action": action, "input": payload}


def child_parent(run, first_child, *, tail=None):
    child = {"name": "NestedBuild", "steps": [first_child]}
    steps = [step("child", "system/child", {"definition": child, "payload": {"input": "artifact"}})]
    if tail:
        steps.append(tail)
    return {"runId": run, "hostId": host, "definition": {"name": "BuildParent", "steps": steps}}


def call(command, request=None, *, error=None):
    proc = subprocess.run(command, input=json.dumps(request).encode() if request is not None else None,
                          capture_output=True, timeout=24)
    if error is not None:
        assert proc.returncode == 1 and not proc.stdout and error in proc.stderr.decode(), proc
        return
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def read(query, *params):
    with sqlite3.connect(db) as sql:
        return sql.execute(query, params).fetchall()


def wait_until(condition, proc):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        assert proc.poll() is None
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("The resumed workflow did not reach the observed child boundary.")


with tempfile.TemporaryDirectory(prefix="blood-native-child-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for file in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                     "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / file).read_text())
    drive = [binary, "workflow-example", db, observations]
    drain = [binary, "workflow-drain", db, observations]
    candidates = [binary, "workflow-ready", "--state", db, "--json"]
    signal = [binary, "deferred", "signal", "--state", db, "--json"]

    invalid = child_parent("parent-invalid", step("unknown", "missing-action", None))
    call(drive, invalid, error="unknown_action")
    cycle = child_parent("parent-cycle", step("loop", "count-lines", "loop", ("loop",)))
    call(drive, cycle, error="invalid_definition")
    assert read("SELECT run_id FROM flows_runs") == []

    parent = child_parent("parent-main", step("gate", "system/wait-for", {"name": "build"}))
    parked = call(drive, parent)
    child_id = parked["waitingToken"]
    assert parked == {"status": "suspended", "outputs": [], "waitingToken": child_id}
    assert len(child_id) == 64
    assert read("SELECT status,waiting_reason,waiting_token,owner_pid FROM flows_runs WHERE run_id = ?", "parent-main") == [
        ("suspended", "blood-child", child_id, None),
    ]
    assert read("SELECT parent_run_id,status FROM flows_runs WHERE run_id = ?", child_id) == [("parent-main", "pending")]
    assert call(candidates, {}) == {"runs": [{"runId": child_id, "reason": "pending"}], "scanned": 1}
    child_wait = call(drive, {"runId": child_id, "hostId": host})
    assert child_wait["status"] == "suspended" and child_wait["waitingToken"] != child_id
    assert call(candidates, {}) == {"runs": [], "scanned": 0}
    assert call(signal, {"token": child_wait["waitingToken"], "value": {"artifact": "done"}})["_tag"] == "Completed"
    assert call(drain, {"hostId": host})["runs"] == [{"runId": child_id, "reason": "event", "status": "completed"}]
    assert call(candidates, {}) == {"runs": [{"runId": "parent-main", "reason": "child"}], "scanned": 1}
    wake = call([binary, "workflow-next-wake", "parent-main", "--state", db, "--json"])
    assert isinstance(wake, int) and wake <= time.time_ns() // 1_000_000
    assert call(drain, {"hostId": host})["runs"] == [{"runId": "parent-main", "reason": "child", "status": "completed"}]
    expected = {"status": "completed", "outputs": [
        {"id": "child", "value": [{"id": "gate", "value": {"artifact": "done"}}]},
    ]}
    assert call(drive, parent) == expected
    assert read("SELECT status FROM flows_blood_child_receipts WHERE parent_id = ?", "parent-main") == [("completed",)]

    # A parked parent replays the predecessor result that determined the
    # child's payload, keeping the same address after either worker exits.
    bound = child_parent("parent-bound", step("payload", "system/input", None))
    bound["definition"]["steps"][0]["input"]["payload"] = {"files": [None], "label": "stable"}
    bound["definition"]["steps"][0]["node"]["dependsOn"] = ["source"]
    bound["definition"]["steps"][0]["inputBindings"] = [
        {"at": ["payload", "files", "0"], "from": "source", "path": ["artifact"]},
    ]
    bound["definition"]["steps"].insert(0, step("source", "echo-input", {"artifact": "雪🚀"}))
    bound_payload = {"files": ["雪🚀"], "label": "stable"}

    def content_digest(value):
        return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()).hexdigest()

    bound_id = content_digest(["parent-bound", "child", "NestedBuild", "key1_" + content_digest(bound_payload)])
    bound_parked = call(drive, bound)
    assert bound_parked == {
        "status": "suspended", "outputs": [{"id": "source", "value": {"artifact": "雪🚀"}}], "waitingToken": bound_id,
    }
    assert call(drive, {"runId": bound_id, "hostId": host}) == {
        "status": "completed", "outputs": [{"id": "payload", "value": bound_payload}],
    }
    bound_result = call(drive, {"runId": "parent-bound", "hostId": host})
    assert bound_result == {"status": "completed", "outputs": [
        bound_parked["outputs"][0], {"id": "child", "value": [{"id": "payload", "value": bound_payload}]},
    ]}
    assert call(drive, bound) == bound_result
    assert read("SELECT run_id FROM flows_runs WHERE parent_run_id='parent-bound'") == [(bound_id,)]
    assert read("SELECT count(*) FROM flows_attempts WHERE run_id='parent-bound'") == [(1,)]

    bad = json.loads(json.dumps(bound))
    bad["runId"] = "parent-mutated-child-definition"
    bad["definition"]["steps"][1]["inputBindings"][0]["at"] = ["definition", "steps", "0", "input"]
    call(drive, bad, error="invalid_definition")
    assert read("SELECT count(*) FROM flows_runs WHERE run_id=?", bad["runId"]) == [(0,)]

    unresolved = json.loads(json.dumps(bound))
    unresolved["runId"] = "parent-unresolved-child-payload"
    unresolved["definition"]["steps"][1]["inputBindings"][0]["path"] = ["missing"]
    call(drive, unresolved, error="unresolved_reference")
    assert read("SELECT count(*) FROM flows_runs WHERE parent_run_id=?", unresolved["runId"]) == [(0,)]
    assert read("SELECT waiting_reason FROM flows_runs WHERE run_id=?", unresolved["runId"]) == [("quarantine",)]

    cancelled_request = child_parent("parent-cancel", step("hold", "system/wait-for", {"name": "hold"}))
    cancel_child = call(drive, cancelled_request)["waitingToken"]
    assert call(drive, {"runId": cancel_child, "hostId": host})["status"] == "suspended"
    cancel = call([binary, "runs", "cancel", "parent-cancel", "--state", db, "--json"])
    assert cancel["_tag"] == "CancelRequested"
    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER reject_child_cancel BEFORE UPDATE OF cancel_requested_at_ms ON flows_runs
            WHEN NEW.parent_run_id = 'parent-cancel'
            BEGIN SELECT RAISE(ABORT, 'fixture rejected child cancellation'); END""")
    call(drive, {"runId": "parent-cancel", "hostId": host}, error="constraint")
    assert read("SELECT status,owner_pid FROM flows_runs WHERE run_id='parent-cancel'") == [("suspended", None)]
    assert read("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = ?", cancel_child) == [(None,)]
    with sqlite3.connect(db) as sql:
        sql.execute("DROP TRIGGER reject_child_cancel")
    assert call(drive, {"runId": "parent-cancel", "hostId": host}) == {"status": "cancelled", "outputs": []}
    assert read("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = ?", cancel_child)[0][0] is not None
    assert call(drain, {"hostId": host})["runs"] == [{"runId": cancel_child, "reason": "cancel", "status": "cancelled"}]

    failed = child_parent("parent-failed", step("bad-input", "fail", None))
    failed_child = call(drive, failed)["waitingToken"]
    inner_failure = call(drive, {"runId": failed_child, "hostId": host})
    assert inner_failure["status"] == "failed" and inner_failure["failedStep"] == "bad-input"
    parent_failure = call(drive, failed)
    assert parent_failure["status"] == "failed" and parent_failure["failedStep"] == "child"
    assert parent_failure["cause"] == inner_failure["cause"]

    rolled = child_parent("parent-rollback", step("once", "count-lines", "rolled"))
    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER reject_parent_park BEFORE UPDATE ON flows_runs
            WHEN NEW.run_id = 'parent-rollback' AND NEW.waiting_reason = 'blood-child'
            BEGIN SELECT RAISE(ABORT, 'fixture rejected park'); END""")
    call(drive, rolled, error="constraint")
    assert read("SELECT status, owner_pid FROM flows_runs WHERE run_id='parent-rollback'") == [("suspended", None)]
    assert read("SELECT run_id FROM flows_runs WHERE parent_run_id='parent-rollback'") == []
    assert read("SELECT child_id FROM flows_blood_child_receipts WHERE parent_id='parent-rollback'") == []
    with sqlite3.connect(db) as sql:
        sql.execute("DROP TRIGGER reject_parent_park")
    rolled_child = call(drive, rolled)["waitingToken"]
    assert call(drive, {"runId": rolled_child, "hostId": host})["status"] == "completed"
    assert call(drive, rolled)["status"] == "completed"

    lost = child_parent("parent-lost", step("once", "count-lines", "lost"))
    lost_child = call(drive, lost)["waitingToken"]
    with sqlite3.connect(db) as sql:
        sql.execute("DELETE FROM flows_runs WHERE run_id=?", (lost_child,))
    assert call(candidates, {})["runs"] == [{"runId": "parent-lost", "reason": "child"}]
    call(drive, lost, error="invalid_result")
    assert read("SELECT run_id FROM flows_runs WHERE parent_run_id='parent-lost'") == []
    assert read("SELECT waiting_reason FROM flows_runs WHERE run_id='parent-lost'") == [("quarantine",)]

    corrupted = child_parent("parent-corrupted", step("once", "count-lines", "child"))
    corrupt_child = call(drive, corrupted)["waitingToken"]
    assert call(drive, {"runId": corrupt_child, "hostId": host})["status"] == "completed"
    with sqlite3.connect(db) as sql:
        sql.execute("UPDATE flows_runs SET state_json=json_remove(state_json, '$.result') WHERE run_id=?",
                    (corrupt_child,))
    call(drive, corrupted, error="invalid_result")
    assert read("SELECT waiting_reason FROM flows_runs WHERE run_id='parent-corrupted'") == [("quarantine",)]
    assert read("SELECT status FROM flows_blood_child_receipts WHERE child_id=?", corrupt_child) == [(None,)]

    replayed = child_parent("parent-replayed", step("once", "count-lines", "child"),
                            tail=step("after-child", "summarize", None, ("child",)))
    retained_child = call(drive, replayed)["waitingToken"]
    assert call(drive, {"runId": retained_child, "hostId": host})["status"] == "completed"
    with subprocess.Popen(drive + ["--pause"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        proc.stdin.write(json.dumps({"runId": "parent-replayed", "hostId": host}).encode())
        proc.stdin.close()
        try:
            wait_until(lambda: len(read("""SELECT run_id FROM flows_attempts WHERE run_id='parent-replayed'
                AND state='running'""")) == 1, proc)
            assert read("SELECT status FROM flows_blood_child_receipts WHERE parent_id='parent-replayed'") == [("completed",)]
            owner = read("SELECT owner_host_id, owner_pid, owner_nonce FROM flows_runs WHERE run_id='parent-replayed'")[0]
            assert owner[1] == proc.pid
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
    with sqlite3.connect(db) as sql:
        sql.execute("DELETE FROM flows_attempts WHERE run_id=?", (retained_child,))
        sql.execute("DELETE FROM flows_runs WHERE run_id=?", (retained_child,))
    result = call(drive, {"runId": "parent-replayed", "hostId": host, "evidence": {
        "expectedOwner": {"hostId": owner[0], "pid": owner[1], "nonce": owner[2]},
        "checkedAtMs": time.time_ns() // 1_000_000, "kind": "same-host-pid-dead",
    }})
    assert result == {"status": "completed", "outputs": [
        {"id": "child", "value": [{"id": "once", "value": 1}]},
        {"id": "after-child", "value": [{"id": "child", "value": [{"id": "once", "value": 1}]}]},
    ]}
    assert read("SELECT run_id FROM flows_runs WHERE run_id=?", retained_child) == []

print("Native child workflows passed separate ownership, event-driven join, cancellation, atomic admission, missing evidence and retained replay.")
