"""Park, answer, re-ask, time out, and replay native HumanTask workflow steps."""

import base64
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
flow = "ReviewFlow-雪"
host = "review-host"
reviewer = "operator"


def step(id_, action, input_, depends=()):
    return {"node": {"id": id_, "kind": "step", "priority": 0, "dependsOn": list(depends)},
            "action": action, "input": input_}


def question(name="approval", kind="confirm", **options):
    return step("review", "system/human-task", {"name": name, "kind": kind, "prompt": "Ready?", **options})


def call(args, payload, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(payload).encode(), capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr.decode().startswith(error), result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def parts(token):
    return json.loads(base64.urlsafe_b64decode(token + "=" * ((-len(token)) % 4)))


with tempfile.TemporaryDirectory(prefix="blood-workflow-review-") as scratch:
    home = Path(scratch).resolve()
    state, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(state) as db:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            db.executescript((fixtures / fixture).read_text())

    def snapshot(run):
        with sqlite3.connect(state) as db:
            row = db.execute("""SELECT status,waiting_reason,waiting_token,waiting_wake_at_ms,waiting_request,owner_pid
                FROM flows_runs WHERE run_id=?""", (run,)).fetchone()
            return row

    def run(run_id, steps=None, error=None):
        payload = {"runId": run_id, "hostId": host}
        if steps is not None:
            payload["definition"] = {"name": flow, "steps": steps, "concurrency": {"steps": 3}}
        return call(["workflow-example", state, observations], payload, error=error)

    def answer(token, value, principal=reviewer):
        return call(["human-task", "answer", "--state", state, "--principal", principal, "--json"],
                    {"token": token, "value": value})["_tag"]

    def ready():
        return {item["runId"]: item["reason"] for item in
                call(["workflow-ready", "--state", state, "--json"], {"limit": 200})["runs"]}

    def clocks(run_id):
        with sqlite3.connect(state) as db:
            return db.execute("""SELECT clock_name,due_at_ms,completed_at_ms FROM flows_clock_deadlines
                WHERE execution_id = ?""", (run_id,)).fetchall()

    for code, body in [
        ("options", question(kind="rank", options=["stable", "stable"])),
        ("schema", question(kind="json", schema={"type": "object", "maxProperties": 1})),
        ("principals", question(allowedPrincipals=[])),
        ("attempts", question(maxAttempts=1.5)),
        ("deadline", question(timeoutMs=-1)),
    ]:
        run(f"bad-{code}", [body], error=f"human_task_request_invalid {code}")
        assert snapshot(f"bad-{code}") is None
    run("colliding-wait", [question(), step("event", "system/wait-for", {"name": "approval#1"}, ("review",))],
        error="human_task_request_invalid address_conflict")

    primary = [question("deploy#🚢", "rank", options=["canary", "stable"], allowedPrincipals=[reviewer],
                        maxAttempts=4, timeoutMs=30000),
               step("after", "summarize", None, ("review",))]
    first = run("happy", primary)
    token = first["waitingToken"]
    due = first["wakeAt"]
    assert first == {"status": "suspended", "outputs": [], "waitingToken": token, "wakeAt": due}
    assert parts(token) == [flow, "happy", "WaitFor/deploy#🚢#1"]
    stored = snapshot("happy")
    assert stored[:4] == ("suspended", "approval", token, due) and stored[5] is None
    assert json.loads(stored[4]) == {"task": "human", "name": "deploy#🚢", "kind": "rank", "prompt": "Ready?",
                                     "options": ["canary", "stable"], "allowedPrincipals": [reviewer],
                                     "attempt": 1, "maxAttempts": 4}
    assert "happy" not in ready()
    assert run("happy") == first
    assert answer(token, ["stable", "canary"], principal="stranger") == "Forbidden"
    assert call(["deferred", "signal", "--state", state, "--json"], {"token": token, "value": ["stable", "canary"]})[
        "_tag"] == "NotWaiting"

    # The rejected answer was durably received. A failure in the rejection
    # journal must roll back consumption and the race winner together.
    assert answer(token, ["stable", "stable"]) == "Completed"
    assert ready()["happy"] == "approval"
    with sqlite3.connect(state) as db:
        db.execute("""CREATE TRIGGER reject_review_journal BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'happy' AND NEW.event_type = 'flows.blood.human-task-rejected'
            BEGIN SELECT RAISE(ABORT, 'simulated rejection record failure'); END""")
    run("happy", error="persistence_failed")
    with sqlite3.connect(state) as db:
        assert db.execute("""SELECT deferred_name,consumed_at_ms FROM flows_deferred_completions
            WHERE execution_id = 'happy'""").fetchall() == [("WaitFor/deploy#🚢#1", None)]
        db.execute("DROP TRIGGER reject_review_journal")
    assert snapshot("happy")[:3] == ("suspended", "released", None)
    second = run("happy")
    next_token = second["waitingToken"]
    assert second["wakeAt"] == due
    assert parts(next_token) == [flow, "happy", "WaitFor/deploy#🚢#2"]
    assert json.loads(snapshot("happy")[4])["attempt"] == 2
    assert answer(token, ["canary", "stable"]) == "NotWaiting"
    assert "happy" not in ready()
    assert answer(next_token, ["canary", "stable"]) == "Completed"
    assert ready()["happy"] == "approval"
    drained = call(["workflow-drain", state, observations], {"hostId": host, "limit": 200})
    assert any(entry == {"runId": "happy", "reason": "approval", "status": "completed"}
               for entry in drained["runs"]), drained
    expected = {"status": "completed", "outputs": [{"id": "review", "value": ["canary", "stable"]},
                {"id": "after", "value": [{"id": "review", "value": ["canary", "stable"]}]}]}
    assert run("happy") == expected
    assert snapshot("happy") == ("completed", None, None, None, None, None)
    assert clocks("happy")[0][:2] == ("HumanTask/deploy#🚢/timeout", due)
    assert clocks("happy")[0][2] is not None
    with sqlite3.connect(state) as db:
        evidence = db.execute("""SELECT payload_json FROM flows_journal_events
            WHERE run_id = 'happy' AND event_type = 'flows.blood.human-task-rejected'""").fetchall()
        assert len(evidence) == 1
        assert json.loads(evidence[0][0])["attempt"] == 1 and "stable" not in evidence[0][0]
        race = db.execute("""SELECT exit_json FROM flows_deferred_completions WHERE execution_id = 'happy'
            AND deferred_name = 'raceAll/HumanTask/deploy#🚢#2'""").fetchone()[0]
        assert json.loads(race)["value"] == {"_tag": "answered", "value": ["canary", "stable"]}

    rejected = run("reject", [question(maxAttempts=2)])
    for _ in range(2):
        assert "wakeAt" not in rejected
        assert answer(rejected["waitingToken"], "not a boolean") == "Completed"
        rejected = run("reject")
    assert rejected["status"] == "failed" and rejected["failedStep"] == "review"
    assert rejected["cause"] == {"_tag": "@smthrs/flow/HumanTaskFailed", "code": "rejected", "task": "approval",
                                 "attempts": 2, "rejections": ["attempt 1: The answer must be a boolean.",
                                                               "attempt 2: The answer must be a boolean."],
                                 "message": '"approval" was asked 2 times without an answer it could accept.'}
    assert run("reject") == rejected and clocks("reject") == []

    shared_question = question("shared")
    shared = run("shared", [shared_question, step("second", "system/human-task", shared_question["input"], ("review",))])
    assert answer(shared["waitingToken"], False) == "Completed"
    assert run("shared") == {"status": "completed", "outputs": [
        {"id": "review", "value": False}, {"id": "second", "value": False}]}

    timeout = run("timeout", [question(timeoutMs=300)])
    wait_until = timeout["wakeAt"]
    if time.time_ns() // 1_000_000 < wait_until:
        time.sleep(max(0, (wait_until - time.time_ns() // 1_000_000) / 1000) + 0.02)
    assert ready()["timeout"] == "approval"
    expired = run("timeout")
    assert expired["status"] == "failed" and expired["cause"]["code"] == "timeout"
    assert expired["cause"]["attempts"] == 1 and expired["cause"]["rejections"] == []
    assert answer(timeout["waitingToken"], True) == "NotWaiting"
    assert run("timeout") == expired and clocks("timeout")[0][2] >= wait_until
    immediate = run("zero", [question(timeoutMs=0)])
    assert immediate["status"] == "failed" and immediate["cause"]["code"] == "timeout"

    cancel = run("cancel", [question(timeoutMs=30000)])
    call(["control", "cancel", "cancel", "--state", state, "--json"],
         {"principal": {"id": reviewer, "kind": "user"}})
    assert answer(cancel["waitingToken"], True) == "NotWaiting"
    assert ready()["cancel"] == "cancel"
    assert run("cancel") == {"status": "cancelled", "outputs": []}
    assert clocks("cancel")[0][2] is not None

print("Native HumanTask workflows passed durable re-asks, deadlines, authorization, cancellation and rollback.")
