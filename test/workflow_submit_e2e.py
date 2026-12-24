"""Submit persisted workflows separately from their native driver."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")


def call(args, source=None):
    return subprocess.run(args, input=None if source is None else json.dumps(source).encode(),
                          capture_output=True, timeout=20)


def success(result):
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def refused(result, error):
    assert result.returncode == 1 and not result.stdout, result
    assert json.loads(result.stderr)["error"] == error, result


def definition(payload, action="count-lines"):
    return {"name": "SubmitExample", "steps": [{
        "node": {"id": "count", "kind": "step", "dependsOn": [], "priority": 0},
        "action": action, "input": payload,
    }]}


with tempfile.TemporaryDirectory(prefix="smithers-submit-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for file in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                     "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / file).read_text())
    submit = [binary, "workflow-submit", db, observations]
    ready = [binary, "workflow-ready", "--state", db, "--json"]
    drain = [binary, "workflow-drain", db, observations]
    drive = [binary, "workflow-example", db, observations]
    base = {"runId": "parent", "definition": definition("two\nlines")}

    refused(call(submit, {"runId": "incomplete"}), "invalid_definition")
    refused(call(submit, {**base, "parentRunId": "parent"}), "invalid_definition")
    wrong = definition(None)
    wrong["steps"][0]["action"] = "absent-action"
    refused(call(submit, {"runId": "unknown", "definition": wrong}), "unknown_action")
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT count(*) FROM flows_runs").fetchone() == (0,)

    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(lambda _: success(call(submit, base)), range(8)))
    first = receipts[0]
    assert all(receipt == first for receipt in receipts)
    assert first["runId"] == "parent" and first["status"] == "pending"
    assert isinstance(first["workflowKey"], str) and first["workflowKey"]
    assert not list(observations.iterdir())
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT status, owner_pid, claim_pid FROM flows_runs").fetchall() == [("pending", None, None)]
        assert sql.execute("SELECT count(*) FROM flows_run_changes").fetchone() == (1,)
    refused(call(submit, {**base, "definition": definition("different")}), "plan_changed")

    attached = {"runId": "attached", "parentRunId": "parent", "definition": definition("one", "summarize")}
    receipt = success(call(submit, attached))
    assert receipt["status"] == "pending"
    assert success(call(submit, attached)) == receipt
    refused(call(submit, {"runId": "attached", "definition": attached["definition"]}), "plan_changed")
    assert success(call(ready, {})) == {"runs": [
        {"runId": "attached", "reason": "pending"}, {"runId": "parent", "reason": "pending"},
    ], "scanned": 2}
    assert not list(observations.iterdir())

    result = success(call(drain, {"hostId": "submit-fixture"}))
    assert result == {"runs": [
        {"runId": "attached", "reason": "pending", "status": "completed"},
        {"runId": "parent", "reason": "pending", "status": "completed"},
    ], "scanned": 2}
    actions = sorted(file.read_text() for file in observations.iterdir())
    assert actions == ["count", "count"]
    assert success(call(submit, base)) == {**first, "status": "completed"}
    assert success(call(drive, {"runId": "parent", "hostId": "submit-fixture"})) == {
        "status": "completed", "outputs": [{"id": "count", "value": 2}],
    }
    assert sorted(file.read_text() for file in observations.iterdir()) == actions
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT parent_run_id FROM flows_runs WHERE run_id = 'attached'").fetchone() == ("parent",)

    for round_ in range(8):
        key = f"conflict-{round_}"
        contenders = [{"runId": key, "definition": definition(payload)} for payload in ("x", "x\ny")]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda request: call(submit, request), contenders))
        assert sorted(result.returncode for result in results) == [0, 1], results
        winner = next(index for index, item in enumerate(results) if item.returncode == 0)
        refused(results[1 - winner], "plan_changed")
        assert success(call(submit, contenders[winner])) == success(results[winner])

    cancel = {"runId": "cancel-pending", "definition": definition("should never execute")}
    assert success(call(submit, cancel))["status"] == "pending"
    requested = success(call([binary, "runs", "cancel", "cancel-pending", "--state", db, "--json"]))
    assert requested["_tag"] == "CancelRequested"
    assert success(call(drive, {"runId": "cancel-pending", "hostId": "submit-fixture"})) == {
        "status": "cancelled", "outputs": [],
    }
    assert success(call(submit, cancel))["status"] == "cancelled"
    assert sorted(file.read_text() for file in observations.iterdir()) == actions

    submit_child = [binary, "workflow-child-submit", db, observations]
    callee = {**definition(None, "system/input"), "name": "child/child"}
    child = {"parentRunId": "child-parent-1", "nodeId": "root.flow.map",
             "payload": {"value": 4}, "definition": callee}
    missing = call(submit_child, child)
    refused(missing, "not_found_row")
    success(call(submit, {"runId": "child-parent-1", "definition": {"name": "ChildParent", "steps": []}}))
    with ThreadPoolExecutor(max_workers=4) as pool:
        children = list(pool.map(lambda _: success(call(submit_child, child)), range(5)))
    child_id = "de42e9de2118e15f0849d62ff3dd52fdb48ceec24692f9caef86b023d35af875"
    assert all(row == children[0] for row in children)
    assert children[0]["runId"] == child_id and children[0]["status"] == "pending"
    refused(call(submit_child, {**child, "definition": {**callee, "steps": []}}), "plan_changed")
    assert success(call(submit_child, {**child, "payload": {"value": 5}}))["runId"] != child_id
    assert success(call(submit_child, {**child, "nodeId": "root.flow.child"}))["runId"] != child_id
    pair = success(call(submit_child, {**child, "payload": {"x": 1, "y": 2}}))
    assert success(call(submit_child, {**child, "payload": {"y": 2, "x": 1}})) == pair
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT parent_run_id, owner_pid, status FROM flows_runs WHERE run_id = ?", (child_id,)).fetchone() == (
            "child-parent-1", None, "pending")
    assert success(call(drive, {"runId": child_id, "hostId": "submit-fixture"})) == {
        "status": "completed", "outputs": [{"id": "count", "value": {"value": 4}}],
    }
    assert success(call(submit_child, child)) == {**children[0], "status": "completed"}

    root = {"runId": "payload-root", "definition": definition(None, "system/input")}
    refused(call(submit, root), "invalid_definition")
    source = {"z": ["snow", -0.0], "a": {"🍁": [True, None]}}
    admitted = success(call(submit, {**root, "payload": source}))
    equiv = {"a": {"🍁": [True, None]}, "z": ["snow", 0]}
    assert success(call(submit, {**root, "payload": equiv})) == admitted
    refused(call(submit, {**root, "payload": {**equiv, "extra": True}}), "plan_changed")
    owner = {"runId": root["runId"], "hostId": "submit-fixture"}
    supplied = call(drive, {**owner, "payload": equiv})
    assert supplied.returncode == 1 and supplied.stderr == b"invalid_definition\n", supplied
    expected = {"status": "completed", "outputs": [{"id": "count", "value": equiv}]}
    assert success(call(drive, owner)) == expected
    assert success(call(drive, owner)) == expected
    assert success(call(submit, {**root, "payload": equiv})) == {**admitted, "status": "completed"}
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT json_extract(state_json, '$.payload') FROM flows_runs WHERE run_id=?",
                           (root["runId"],)).fetchone()[0] == '{"a":{"🍁":[true,null]},"z":["snow",0]}'
        attempts = sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id=?", (root["runId"],)).fetchone()
        assert attempts == (0,), attempts
    invalid_step = {**root, "runId": "payload-static", "definition": definition(4, "system/input")}
    refused(call(submit, {**invalid_step, "payload": 4}), "invalid_definition")
    null_root = {"runId": "payload-null", "definition": definition(None, "system/input"), "payload": None}
    assert success(call(submit, null_root))["status"] == "pending"
    assert success(call(drive, {"runId": "payload-null", "hostId": "submit-fixture"})) == {
        "status": "completed", "outputs": [{"id": "count", "value": None}],
    }

print("Workflow submit passed concurrent idempotence, plan conflicts, child identity, cancellation, and separate native dispatch.")
