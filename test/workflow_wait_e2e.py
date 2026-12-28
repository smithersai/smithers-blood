"""Exercise parked workflows through normal processes, durable signals, and restart."""

import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "waiting-workflow"
flow = "BuildWait雪"


def argv(db, observations):
    return [binary, "workflow-example", db, observations]


def call(args, data=None, error=None):
    result = subprocess.run(args, input=None if data is None else json.dumps(data).encode(),
                            capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert result.stderr.decode().strip().startswith(error), result
        return result
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def token(run, name, flow_name=flow):
    frame = json.dumps([flow_name, run, name], ensure_ascii=False, separators=(",", ":"))
    return base64.urlsafe_b64encode(frame.encode()).decode().rstrip("=")


def create(run, request=None, *, twice=False):
    def step(id_, action, input_, depends=()):
        return {"node": {"id": id_, "kind": "step", "priority": 0, "dependsOn": list(depends)},
                "action": action, "input": input_}
    steps = [step("pre", "count-lines", "a\nb"), step("review", "system/wait-for",
                                                       {"name": "review"} if request is None else request, ("pre",))]
    dependencies = ("pre", "review")
    if twice:
        steps.append(step("release", "system/wait-for", {"name": "release"}, ("review",)))
        dependencies += ("release",)
    steps.append(step("post", "summarize", None, dependencies))
    return {"runId": run, "hostId": host, "definition": {"name": flow, "steps": steps}}


with tempfile.TemporaryDirectory(prefix="blood-workflow-wait-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as writer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            writer.executescript((fixtures / fixture).read_text())
        writer.execute("""ALTER TABLE flows_runs ADD COLUMN execution_flow TEXT
            GENERATED ALWAYS AS (json_extract(state_json, '$.flowName')) VIRTUAL""")

    workflow = argv(db, observations)
    signal = [binary, "deferred", "signal", "--state", db, "--json"]

    def resume(run, **keyword):
        return call(workflow, {"runId": run, "hostId": host, **keyword})

    def fields(run):
        with sqlite3.connect(db) as reader:
            return reader.execute("""SELECT status, owner_pid, waiting_reason, waiting_token, waiting_request
                FROM flows_runs WHERE run_id = ?""", (run,)).fetchone()

    def completion_events(run, kind="consumed"):
        with sqlite3.connect(db) as reader:
            return [json.loads(row[0]) for row in reader.execute("""SELECT payload_json FROM flows_journal_events
                WHERE run_id = ? AND event_type = ? ORDER BY seq""", (run, "flows.engine.deferred-" + kind))]

    review = token("two-waits", "WaitFor/review")
    release = token("two-waits", "WaitFor/release")
    parked = call(workflow, create("two-waits", twice=True))
    assert parked == {"status": "suspended", "outputs": [{"id": "pre", "value": 2}], "waitingToken": review}
    assert fields("two-waits") == ("suspended", None, "event", review, None)
    summary = call([binary, "control", "summary", "two-waits", "--state", db, "--json"])
    assert summary["status"] == "parked" and [wait["name"] for wait in summary["pendingWaits"]] == ["review"]
    assert resume("two-waits") == parked
    assert len(list(observations.iterdir())) == 1
    with sqlite3.connect(db) as reader:
        assert reader.execute("SELECT count(*) FROM flows_consensus_leases").fetchone() == (0,)

    review_value = {"approved": True, "checks": ["compile", "test"]}
    assert call(signal, {"token": review, "value": review_value})["_tag"] == "Completed"
    second = resume("two-waits")
    assert second["waitingToken"] == release and second["outputs"][-1]["value"] == review_value
    assert fields("two-waits") == ("suspended", None, "event", release, None)
    assert resume("two-waits") == second
    assert [event["deferredName"] for event in completion_events("two-waits")] == ["WaitFor/review"]
    assert call(signal, {"token": review, "value": "ignored"}) == {"_tag": "NotWaiting"}
    assert call(signal, {"token": release, "value": None})["_tag"] == "Completed"
    completed = resume("two-waits")
    assert completed == resume("two-waits")
    assert completed["status"] == "completed"
    assert completed["outputs"][-1] == {"id": "post", "value": [
        {"id": "pre", "value": 2}, {"id": "review", "value": review_value}, {"id": "release", "value": None}]}
    assert fields("two-waits") == ("completed", None, None, None, None)
    assert [event["deferredName"] for event in completion_events("two-waits")] == ["WaitFor/review", "WaitFor/release"]
    assert len(list(observations.iterdir())) == 2

    cancel_token = token("cancel-wait", "WaitFor/review")
    assert call(workflow, create("cancel-wait", {"token": cancel_token}))["waitingToken"] == cancel_token
    assert call([binary, "runs", "cancel", "cancel-wait", "--state", db, "--json"])["_tag"] == "CancelRequested"
    assert call(signal, {"token": cancel_token, "value": True}) == {"_tag": "NotWaiting"}
    expected_cancel = {"status": "cancelled", "outputs": [{"id": "pre", "value": 2}]}
    actual = resume("cancel-wait")
    assert actual == expected_cancel, actual
    assert resume("cancel-wait") == expected_cancel
    assert fields("cancel-wait") == ("cancelled", None, None, None, None)
    assert not completion_events("cancel-wait")

    # An upstream completion can contain a stored interruption. The interruption
    # is a terminal failure outcome, so the run never parks on the same gate again.
    failed = call(workflow, create("failure"))
    assert failed["status"] == "suspended"
    cause = {"_id": "Cause", "reasons": [{"_tag": "Interrupt"}]}
    at = time.time_ns() // 1_000_000
    with sqlite3.connect(db) as writer:
        writer.execute("""INSERT INTO flows_deferred_completions
            (flow_name, execution_id, deferred_name, exit_json, completed_at_ms) VALUES (?, 'failure', ?, ?, ?)""",
                       (flow, "WaitFor/review", json.dumps({"_id": "Exit", "_tag": "Failure", "cause": cause}), at))
    failed = resume("failure")
    assert failed["status"] == "failed" and failed["failedStep"] == "review" and failed["cause"] == cause
    assert fields("failure") == ("failed", None, None, None, None)

    # A failure appending the consumption record leaves the signal intact and
    # the wait marker unmodified. The next owner can replay that same value.
    abort = call(workflow, create("abort"))
    assert call(signal, {"token": abort["waitingToken"], "value": 17})["_tag"] == "Completed"
    with sqlite3.connect(db) as writer:
        writer.execute("""CREATE TRIGGER fail_consumption BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'abort' AND NEW.event_type = 'flows.engine.deferred-consumed'
            BEGIN SELECT RAISE(ABORT, 'consumption write fault'); END""")
    call(workflow, {"runId": "abort", "hostId": host}, error="persistence_failed journal")
    with sqlite3.connect(db) as reader:
        assert reader.execute("SELECT consumed_at_ms FROM flows_deferred_completions WHERE execution_id = 'abort'").fetchone() == (None,)
        assert reader.execute("SELECT waiting_reason,owner_pid FROM flows_runs WHERE run_id = 'abort'").fetchone() == ("released", None)
        reader.execute("DROP TRIGGER fail_consumption")
    assert not completion_events("abort")
    recovered = resume("abort")
    assert recovered["status"] == "completed" and recovered["outputs"][1]["value"] == 17
    assert len(completion_events("abort")) == 1

    # Releasing the lease and publishing the waiting token are one transaction.
    # Race another process re-driving an already parked round with its signal.
    with ThreadPoolExecutor(max_workers=2) as pool:
        for index in range(12):
            run = f"resume-race-{index}"
            initial = call(workflow, create(run))
            signal_input = {"token": initial["waitingToken"], "value": index}
            wake = pool.submit(call, signal, signal_input)
            driver = pool.submit(resume, run)
            assert wake.result()["_tag"] == "Completed"
            result = driver.result()
            if result["status"] == "suspended":
                result = resume(run)
            assert result["status"] == "completed" and result["outputs"][1]["value"] == index
            assert len(completion_events(run)) == 1

    for invalid, request, error in [
        ("missing", {}, "missing_target"),
        ("ambiguous", {"name": "x", "token": "x"}, "ambiguous_target"),
        ("malformed", {"token": "bad token"}, "malformed_token"),
        ("foreign", {"token": token("other", "WaitFor/review")}, "foreign_execution"),
        ("foreign-flow", {"token": token("foreign-flow", "WaitFor/review", "Different")}, "foreign_execution"),
    ]:
        call(workflow, create(invalid, request), error="wait_for_request_invalid " + error)
        assert fields(invalid) is None

    # The cancellation is claimed by a fresh process. Only durable action
    # successes should be restored. Never re-invoke an effect or consume a wait.
    for name, action, value, expected in [
        ("cancel-text", "echo-input", "snow 雪", "snow 雪"),
        ("cancel-null", "echo-input", None, None),
        ("cancel-false", "echo-input", False, False),
        ("cancel-zero", "echo-input", 0, 0),
        ("cancel-object", "echo-input", {"z": 1, "a": [True]}, {"a": [True], "z": 1}),
        ("cancel-list", "echo-input", [None, 0, "ok"], [None, 0, "ok"]),
        ("cancel-count", "count-lines", "first\nsecond\nthird", 3),
        ("cancel-retry", "flaky", None, 2),
        ("cancel-irreversible", "publish-summary", None, []),
    ]:
        plan = create(name)
        first = plan["definition"]["steps"][0]
        first.update(action=action, input=value)
        if action == "flaky":
            first["retry"] = {"initialMs": 5, "factor": 2, "maxMs": 20, "maxAttempts": 2}
        parked = call(workflow, plan)
        assert parked["status"] == "suspended" and parked["outputs"] == [{"id": "pre", "value": expected}]
        assert resume(name) == parked
        observed = set(observations.iterdir())
        assert call([binary, "runs", "cancel", name, "--state", db, "--json"])["_tag"] == "CancelRequested"
        cancelled = resume(name)
        assert cancelled == {"status": "cancelled", "outputs": parked["outputs"]}, (name, cancelled)
        assert resume(name) == cancelled
        assert set(observations.iterdir()) == observed
        assert not completion_events(name)

    for width in (1, 3):
        name = f"cancel-wave-{width}"
        plan = create(name)
        steps = plan["definition"]["steps"]
        steps.insert(1, {"node": {"id": "other", "kind": "step", "priority": 0, "dependsOn": []},
                         "action": "echo-input", "input": {"kept": True}})
        steps[2]["node"]["dependsOn"].append("other")
        plan["definition"]["concurrency"] = {"steps": width}
        parked = call(workflow, plan)
        assert parked["status"] == "suspended" and len(parked["outputs"]) == 2
        observed = set(observations.iterdir())
        assert call([binary, "runs", "cancel", name, "--state", db, "--json"])["_tag"] == "CancelRequested"
        cancelled = resume(name)
        assert cancelled["status"] == "cancelled"
        assert {item["id"]: item["value"] for item in cancelled["outputs"]} == {"pre": 2, "other": {"kept": True}}
        assert len(cancelled["outputs"]) == 2 and resume(name) == cancelled
        assert set(observations.iterdir()) == observed

    # Every parking path rechecks the consensus lease in its own transaction. Hand the
    # lease to a successor at the renewal before the park while the run row stays put.
    with sqlite3.connect(db) as writer:
        writer.execute("""CREATE TRIGGER lease_handoff AFTER UPDATE OF heartbeat_at_ms ON flows_runs
            WHEN NEW.run_id LIKE 'fenced-%' AND OLD.status = 'running' AND NEW.status = 'running'
            BEGIN UPDATE flows_consensus_leases SET owner_nonce = 'successor' WHERE run_id = NEW.run_id; END""")

    def lone_step(action, input_):
        return {"name": flow, "steps": [{"node": {"id": "gate", "kind": "step", "priority": 0, "dependsOn": []},
                                         "action": action, "input": input_}]}

    member = {"name": "a", "child": {"definition": lone_step("system/wait-for", {"name": "a"}), "payload": None}}
    for kind, action, input_ in [
        ("event", "system/wait-for", {"name": "gate"}),
        ("timer", "system/sleep", {"millis": 9000000}),
        ("review", "system/human-task", {"name": "gate", "kind": "confirm", "prompt": "Ready?"}),
        ("race", "system/race", {"members": [member, {**member, "name": "b"}], "mode": "race", "count": 1}),
    ]:
        run = "fenced-" + kind
        call(workflow, {"runId": run, "hostId": host, "definition": lone_step(action, input_)}, error="fence_lost")
        status, owner_pid, *waiting = fields(run)
        assert status == "running" and owner_pid is not None and waiting == [None, None, None], (kind, fields(run))
        with sqlite3.connect(db) as reader:
            assert reader.execute("SELECT owner_nonce FROM flows_consensus_leases WHERE run_id = ?", (run,)).fetchall() == [
                ("successor",)], kind

print("Workflow waits passed park, repeated restart, two chained signals, cancellation, stored interruption, and consumption rollback recovery.")
