"""Drive a compiled Blood workflow through a real worker crash and restart."""

import json
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).resolve().parent / "fixtures"
host = "workflow-test-host"


def node(name, action, dependencies=(), value=None, priority=0):
    return {
        "node": {"id": name, "kind": "step", "priority": priority, "dependsOn": list(dependencies)},
        "action": action,
        "input": value,
    }


def document(run_id, second="summarize"):
    return {
        "runId": run_id,
        "hostId": host,
        "definition": {
            "name": "BuildSummary",
            "steps": [
                node("input", "count-lines", value="compile\ntest\npackage"),
                node("summary", second, ("input",)),
            ],
        },
    }


def evidence(owner):
    return {"expectedOwner": owner, "checkedAtMs": time.time_ns() // 1_000_000, "kind": "same-host-pid-dead"}


def argv(db, observations, pause=False):
    return [binary, "workflow-example", db, observations] + (["--pause"] if pause else [])


def call(db, observations, request, expected=None):
    result = subprocess.run(argv(db, observations), input=json.dumps(request).encode(), capture_output=True, timeout=20)
    if expected is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr.decode().strip() == expected, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def attempts(db, run):
    with sqlite3.connect(db) as reader:
        return reader.execute(
            "SELECT state, started_at_ms, finished_at_ms, meta_json, outcome_json FROM flows_attempts "
            "WHERE run_id = ? ORDER BY state",
            (run,),
        ).fetchall()


def start_paused(db, observations, request, action):
    proc = subprocess.Popen(argv(db, observations, True), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    proc.stdin.write(json.dumps(request).encode())
    proc.stdin.close()
    for _ in range(600):
        if (observations / f"{proc.pid}-{action}").exists():
            break
        if proc.poll() is not None:
            raise AssertionError((proc.returncode, proc.stdout.read(), proc.stderr.read(),
                                  attempts(db, request["runId"]), sorted(path.name for path in observations.iterdir())))
        time.sleep(0.025)
    else:
        proc.kill()
        proc.wait(10)
        raise AssertionError("worker did not reach the action boundary")
    with sqlite3.connect(db) as reader:
        owner = reader.execute(
            "SELECT owner_host_id, owner_pid, owner_nonce FROM flows_runs WHERE run_id = ?",
            (request["runId"],),
        ).fetchone()
    assert owner[:2] == (host, proc.pid)
    return proc, dict(zip(("hostId", "pid", "nonce"), owner))


def kill(proc):
    if proc.poll() is None:
        proc.kill()
    assert proc.wait(10) == -signal.SIGKILL
    proc.stdout.close()
    proc.stderr.close()


with tempfile.TemporaryDirectory(prefix="blood-workflow-") as temp:
    db = Path(temp).resolve() / "engine.sqlite"
    observations = Path(temp).resolve() / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as writer:
        for name in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql", "journal_consensus_v6.sql"):
            writer.executescript((fixtures / name).read_text())

    request = document("worker-crash")
    proc, owner = start_paused(db, observations, request, "summarize")
    try:
        before = attempts(db, "worker-crash")
        assert [row[0] for row in before] == ["running", "succeeded"], before
        call(db, observations, request, "busy")
        changed = document("worker-crash")
        changed["definition"]["steps"][0]["input"] = "changed"
        call(db, observations, changed, "plan_changed")
        assert not list(observations.glob("*-publish-summary"))
    finally:
        kill(proc)

    answer = call(db, observations, {"runId": request["runId"], "hostId": host, "evidence": evidence(owner)})
    assert answer == {
        "status": "completed", "outputs": [{"id": "input", "value": 3},
                                           {"id": "summary", "value": [{"id": "input", "value": 3}]}],
    }
    assert len(list(observations.glob("*-count-lines"))) == 1
    assert len(list(observations.glob("*-summarize"))) == 2
    after = attempts(db, "worker-crash")
    assert len(after) == 2 and all(row[0] == "succeeded" for row in after), after
    assert sorted(row[1] for row in before) == sorted(row[1] for row in after)
    with sqlite3.connect(db) as reader:
        events = reader.execute(
            "SELECT event_type, count(*) FROM flows_journal_events WHERE run_id = ? GROUP BY event_type ORDER BY event_type",
            ("worker-crash",),
        ).fetchall()
    assert events == [("flows.engine.attempt-finished", 2), ("flows.engine.attempt-started", 2)], events
    assert call(db, observations, request) == answer
    assert len(list(observations.glob("*-summarize"))) == 2
    call(db, observations, changed, "plan_changed")

    uncertain = document("irreversible-crash", "publish-summary")
    proc, owner = start_paused(db, observations, uncertain, "publish-summary")
    kill(proc)
    call(db, observations, {**uncertain, "evidence": evidence(owner)}, "unresolved_attempt")
    assert len(list(observations.glob("*-publish-summary"))) == 1

    failure = document("typed-failure", "fail")
    result = call(db, observations, failure)
    assert result == {
        "status": "failed", "outputs": [{"id": "input", "value": 3}], "failedStep": "summary",
        "cause": {"reasons": [{"_tag": "Fail", "error": {"_tag": "InvalidBuildInput"}}]},
    }
    assert call(db, observations, failure) == result
    assert len(list(observations.glob("*-fail"))) == 1

    cancelled = document("cancelled-workflow")
    proc, owner = start_paused(db, observations, cancelled, "summarize")
    try:
        result = subprocess.run([binary, "runs", "cancel", "cancelled-workflow", "--state", db, "--json"],
                                capture_output=True, timeout=10)
        assert result.returncode == 0, result
    finally:
        kill(proc)
    assert call(db, observations, {**cancelled, "evidence": evidence(owner)}) == {"status": "cancelled", "outputs": []}
    assert call(db, observations, cancelled) == {"status": "cancelled", "outputs": []}

    diamond = {
        **document("diamond"),
        "definition": {
            "name": "Diamond",
            "steps": [
                node("publish", "publish-summary", ("first", "second"), priority=10),
                node("first", "summarize", ("input",)),
                node("second", "summarize", ("input",)),
                node("input", "count-lines", value="build\npackage"),
            ],
        },
    }
    result = call(db, observations, diamond)
    assert result["status"] == "completed" and [item["id"] for item in result["outputs"]] == [
        "input", "first", "second", "publish",
    ]
    assert len(attempts(db, "diamond")) == 4
    cycle = document("cycle")
    cycle["definition"]["steps"][0]["node"]["dependsOn"] = ["summary"]
    call(db, observations, cycle, "invalid_definition")
    with sqlite3.connect(db) as reader:
        assert reader.execute("SELECT count(*) FROM flows_runs WHERE run_id = 'cycle'").fetchone() == (0,)

print("Blood workflow passed real SIGKILL recovery, terminal replay, plan fencing, typed failure, and cancellation.")
