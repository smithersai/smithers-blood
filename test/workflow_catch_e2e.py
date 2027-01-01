"""Verify durable entry into a recovery arm after a typed workflow failure."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "catch-fixture"
failure = {"_tag": "InvalidBuildInput"}
failed_cause = {"reasons": [{"_tag": "Fail", "error": failure}]}


def step(label, action, payload=None, needs=()):
    return {"node": {"id": label, "kind": "step", "dependsOn": list(needs), "priority": 0},
            "action": action, "input": payload}


def plan(run, protected, recovery=None, tag="InvalidBuildInput"):
    body = {"protected": {"definition": {"name": "ProtectedArm", "steps": [protected]}, "payload": None},
            "recovery": {"name": "RecoveryArm", "steps": recovery or [step("error", "system/input")]}}
    if tag is not None:
        body["tag"] = tag
    return {"runId": run, "hostId": host,
            "definition": {"name": "CatchExample", "steps": [step("recover", "system/catch", body)]}}


def call(command, request=None, *, error=None):
    result = subprocess.run(command, input=json.dumps(request).encode() if request is not None else None,
                            capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and result.stdout == b"" and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def read(query, *params):
    with sqlite3.connect(db) as sql:
        return sql.execute(query, params).fetchall()


def run_id(id_, *, error=None):
    return call(drive, {"runId": id_, "hostId": host}, error=error)


def children(parent):
    return read("SELECT run_id, status FROM flows_runs WHERE parent_run_id = ? ORDER BY run_id", parent)


with tempfile.TemporaryDirectory(prefix="blood-workflow-catch-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for file in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                     "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / file).read_text())

    drive = [binary, "workflow-example", db, observations]
    ready = [binary, "workflow-ready", "--state", db, "--json"]
    drain = [binary, "workflow-drain", db, observations]
    signal = [binary, "deferred", "signal", "--state", db, "--json"]
    cancel = [binary, "runs", "cancel"]

    malformed = plan("invalid", step("untouched", "count-lines", "ok"), [step("unknown", "missing-action")])
    call(drive, malformed, error="unknown_action")
    assert read("SELECT count(*) FROM flows_runs") == [(0,)]
    assert not list(observations.iterdir())

    authored = plan("matched", step("protected-once", "fail"), [
        step("error", "system/input"),
        step("approve", "system/wait-for", {"name": "grant"}, ("error",)),
    ])
    protected = call(drive, authored)["waitingToken"]
    assert children("matched") == [(protected, "pending")]
    assert run_id(protected)["cause"] == failed_cause
    recovery = run_id("matched")["waitingToken"]
    assert recovery != protected
    assert set(children("matched")) == {(protected, "failed"), (recovery, "pending")}
    held = run_id(recovery)
    assert held["status"] == "suspended" and held["outputs"] == [{"id": "error", "value": failure}]
    assert run_id("matched")["waitingToken"] == recovery
    assert call(ready, {})["runs"] == []
    assert call(signal, {"token": held["waitingToken"], "value": {"approved": True}})["_tag"] == "Completed"
    assert call(drain, {"hostId": host})["runs"] == [{"runId": recovery, "reason": "event", "status": "completed"}]
    settled = {"status": "completed", "outputs": [{"id": "recover", "value": [
        {"id": "error", "value": failure}, {"id": "approve", "value": {"approved": True}},
    ]}]}
    assert run_id("matched") == settled
    assert call(drive, authored) == settled
    assert [file.read_text() for file in observations.iterdir()].count("protected-once") == 1

    succeeds = plan("success", step("normal", "count-lines", "a\nb"))
    success_child = call(drive, succeeds)["waitingToken"]
    assert run_id(success_child)["status"] == "completed"
    assert run_id("success") == {"status": "completed", "outputs": [
        {"id": "recover", "value": [{"id": "normal", "value": 2}]},
    ]}
    assert children("success") == [(success_child, "completed")]

    # System actions persist their public typed error directly. A catch
    # binds that same error as recovery input, even after reopening the DB.
    for name, tag, protected_step in (
        ("review-catch", "@smthrs/flow/HumanTaskFailed", step("ask", "system/human-task", {
            "name": "change", "kind": "confirm", "prompt": "Continue?", "maxAttempts": 1,
        })),
        ("timer-catch", "@smthrs/flow/SleepRequestInvalid",
         step("timer", "system/sleep", {"millis": 9007199254740991})),
    ):
        request = plan(name, protected_step, tag=tag)
        child = call(drive, request)["waitingToken"]
        if name == "review-catch":
            pending = run_id(child)
            reply = call([binary, "human-task", "answer", "--state", db, "--principal", "reviewer", "--json"],
                         {"token": pending["waitingToken"], "value": "not a boolean"})
            assert reply["_tag"] == "Completed"
        failure = run_id(child)
        assert failure["status"] == "failed" and failure["cause"]["_tag"] == tag, failure
        assert failure["cause"]["code"] == ("rejected" if name == "review-catch" else "invalid_deadline")
        next_arm = run_id(name)
        assert next_arm["status"] == "suspended", next_arm
        recovery = next_arm["waitingToken"]
        values = [{"id": "error", "value": failure["cause"]}]
        assert run_id(recovery) == {"status": "completed", "outputs": values}
        recovered = {"status": "completed", "outputs": [{"id": "recover", "value": values}]}
        assert run_id(name) == call(drive, request) == recovered
        assert run_id(child) == failure
        assert set(children(name)) == {(child, "failed"), (recovery, "completed")}

    mismatched = plan("mismatched", step("wrong", "fail"), tag="OtherFailure")
    unmatched_child = call(drive, mismatched)["waitingToken"]
    assert run_id(unmatched_child)["cause"] == failed_cause
    assert run_id("mismatched") == {"status": "failed", "outputs": [], "failedStep": "recover", "cause": failed_cause}
    assert children("mismatched") == [(unmatched_child, "failed")]

    cancellation = plan("cancelled-child", step("remote", "system/wait-for", {"name": "hold"}), tag=None)
    cancelled_child = call(drive, cancellation)["waitingToken"]
    assert run_id(cancelled_child)["status"] == "suspended"
    assert call([*cancel, cancelled_child, "--state", db, "--json"])["_tag"] == "CancelRequested"
    assert run_id(cancelled_child)["status"] == "cancelled"
    cancelled = run_id("cancelled-child")
    assert cancelled["status"] == "failed"
    assert cancelled["cause"] == {"_tag": "ChildCancelled", "runId": cancelled_child}
    assert children("cancelled-child") == [(cancelled_child, "cancelled")]

    halted = plan("unresolved", step("bad-result", "invalid-result"), tag=None)
    quarantined = call(drive, halted)["waitingToken"]
    run_id(quarantined, error="invalid_result")
    assert run_id("unresolved")["waitingToken"] == quarantined
    assert children("unresolved") == [(quarantined, "suspended")]
    assert read("SELECT waiting_reason FROM flows_runs WHERE run_id = ?", quarantined) == [("quarantine",)]
    assert call(ready, {})["runs"] == []

    abort = plan("cancel-recovery", step("bad", "fail"), [
        step("wait-forever", "system/wait-for", {"name": "hold"})
    ], tag=None)
    aborted = call(drive, abort)["waitingToken"]
    assert run_id(aborted)["cause"] == failed_cause
    abort_recovery = run_id("cancel-recovery")["waitingToken"]
    assert run_id(abort_recovery)["status"] == "suspended"
    assert call([*cancel, "cancel-recovery", "--state", db, "--json"])["_tag"] == "CancelRequested"
    assert run_id("cancel-recovery")["status"] == "cancelled"
    assert call(drain, {"hostId": host})["runs"] == [
        {"runId": abort_recovery, "reason": "cancel", "status": "cancelled"}
    ]
    assert set(children("cancel-recovery")) == {(aborted, "failed"), (abort_recovery, "cancelled")}

print("Workflow catch passed typed recovery, parked replay, filter mismatch, cancellation, and defect isolation.")
