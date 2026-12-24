"""Prove normal handlers overlap, preserve ownership and obey both permit limits."""

import json
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "parallel-worker"


def node(id_, action, *, kind="step", deps=()):
    return {"node": {"id": id_, "kind": kind, "priority": 0, "dependsOn": list(deps)}, "action": action, "input": None}


def result(command, body):
    proc = subprocess.run(command, input=json.dumps(body).encode(), capture_output=True, timeout=24)
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def workflow(run, nodes, *, steps=2, agents=1):
    return {"runId": run, "hostId": host, "definition": {"name": "Parallel",
        "steps": nodes, "concurrency": {"steps": steps, "agents": agents}}}


with tempfile.TemporaryDirectory(prefix="blood-workflow-parallel-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for file in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql", "journal_consensus_v6.sql"):
            sql.executescript((fixtures / file).read_text())
    command = [binary, "workflow-example", db, observations]

    can_share = workflow("overlap", [
        node("first", "join-a", kind="agent"), node("second", "join-b"), node("join", "summarize", deps=("first", "second")),
    ])
    completed = result(command, can_share)
    assert completed == {"status": "completed", "outputs": [
        {"id": "first", "value": "join-a"}, {"id": "second", "value": "join-b"},
        {"id": "join", "value": [{"id": "first", "value": "join-a"}, {"id": "second", "value": "join-b"}]},
    ]}
    assert result(command, {"runId": "overlap", "hostId": host}) == completed
    assert len(list(observations.iterdir())) == 3

    # The release node depends only on the quick peer. A wave barrier would
    # leave the other handler waiting for a node that cannot be admitted.
    streaming = workflow("stream", [
        node("quick", "summarize"), node("slow", "release-after"),
        node("gate", "release-gate", deps=("quick",)),
    ])
    result_stream = result(command, streaming)
    assert result_stream == {"status": "completed", "outputs": [
        {"id": "quick", "value": []}, {"id": "slow", "value": "release-after"},
        {"id": "gate", "value": [{"id": "quick", "value": []}]},
    ]}

    first = len(list(observations.glob("*-join-a")))
    second = len(list(observations.glob("*-join-b")))
    agent_bound = workflow("agent-bound", [node("a", "join-a", kind="agent"), node("b", "join-b", kind="agent")])
    limited = result(command, agent_bound)
    assert limited["status"] == "failed" and limited["failedStep"] == "a"
    assert limited["cause"]["reasons"][0]["error"]["_tag"] == "ParallelPeerMissing"
    assert len(list(observations.glob("*-join-a"))) == first + 1
    assert len(list(observations.glob("*-join-b"))) == second

    both = workflow("failed-sibling", [
        node("fails", "fail"), node("survives", "summarize"), node("blocked", "summarize", deps=("fails",)),
    ])
    failed = result(command, both)
    assert failed["status"] == "failed" and failed["failedStep"] == "fails"
    assert failed["outputs"] == [{"id": "survives", "value": []}]
    assert result(command, {"runId": "failed-sibling", "hostId": host}) == failed
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'failed-sibling'").fetchone() == (2,)
    changed = workflow("failed-sibling", both["definition"]["steps"], steps=3)
    error = subprocess.run(command, input=json.dumps(changed).encode(), capture_output=True, timeout=8)
    assert error.returncode == 1 and error.stderr.strip() == b"plan_changed"
    for count in (0, 65):
        invalid = workflow("invalid-concurrency", [node("item", "summarize")], steps=count)
        error = subprocess.run(command, input=json.dumps(invalid).encode(), capture_output=True, timeout=8)
        assert error.returncode == 1 and error.stderr.strip() == b"invalid_definition"

    aborting = workflow("coordinator-aborted", [
        {**node("fast", "count-lines"), "input": "one"},
        node("long", "hold-a"),
        node("dependent", "summarize", deps=("fast",)),
    ])
    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER refuse_third_attempt BEFORE INSERT ON flows_attempts
            WHEN NEW.run_id = 'coordinator-aborted'
                AND (SELECT count(*) FROM flows_attempts WHERE run_id = NEW.run_id) >= 2
            BEGIN SELECT RAISE(ABORT, 'admission failure'); END""")
    abort = subprocess.run(command + ["--pause"], input=json.dumps(aborting).encode(), capture_output=True, timeout=12)
    assert abort.returncode == 1 and not abort.stdout and abort.stderr.strip() == b"constraint", abort
    with sqlite3.connect(db) as sql:
        assert sql.execute("""SELECT status,owner_pid,waiting_reason FROM flows_runs
            WHERE run_id = 'coordinator-aborted'""").fetchone() == ("suspended", None, "released")
        assert sorted(row[0] for row in sql.execute("""SELECT state FROM flows_attempts
            WHERE run_id = 'coordinator-aborted'""")) == ["running", "succeeded"]
        sql.execute("DROP TRIGGER refuse_third_attempt")
    assert result(command, {"runId": "coordinator-aborted", "hostId": host})["status"] == "completed"

    def invoke_paused(run):
        plan = workflow(run, [node("a", "hold-a"), node("b", "hold-b")])
        proc = subprocess.Popen(command + ["--pause"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        proc.stdin.write(json.dumps(plan).encode())
        proc.stdin.close()
        until = time.monotonic() + 12
        while time.monotonic() < until:
            if all((observations / f"{proc.pid}-1-hold-{side}").exists() for side in ("a", "b")):
                return proc
            if proc.poll() is not None:
                raise AssertionError((proc.returncode, proc.stdout.read(), proc.stderr.read()))
            time.sleep(0.025)
        proc.kill()
        proc.wait(5)
        raise AssertionError("parallel handlers did not overlap")

    killed = invoke_paused("killed")
    with sqlite3.connect(db) as sql:
        owner = dict(zip(("hostId", "pid", "nonce"), sql.execute("""SELECT owner_host_id,owner_pid,owner_nonce
            FROM flows_runs WHERE run_id = 'killed'""").fetchone()))
        assert owner["pid"] == killed.pid
        assert sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'killed' AND state = 'running'").fetchone() == (2,)
    killed.kill()
    assert killed.wait(5) == -signal.SIGKILL
    killed.stdout.close()
    killed.stderr.close()
    recovered = result(command, {"runId": "killed", "hostId": host, "evidence": {
        "expectedOwner": owner, "checkedAtMs": time.time_ns() // 1_000_000, "kind": "same-host-pid-dead",
    }})
    assert recovered == {"status": "completed", "outputs": [{"id": "a", "value": []}, {"id": "b", "value": []}]}
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT attempt, state FROM flows_attempts WHERE run_id = 'killed'").fetchall() == [(1, "succeeded"), (1, "succeeded")]
        assert sql.execute("""SELECT count(*) FROM flows_journal_events WHERE run_id = 'killed' AND
            event_type = 'flows.engine.attempt-started'""").fetchone() == (2,)

    interrupted = invoke_paused("cancelled")
    try:
        request = subprocess.run([binary, "runs", "cancel", "cancelled", "--state", db, "--json"],
                                 capture_output=True, timeout=8)
        assert request.returncode == 0 and json.loads(request.stdout)["_tag"] == "CancelRequested"
        assert interrupted.wait(14) == 0
        assert json.loads(interrupted.stdout.read()) == {"status": "cancelled", "outputs": []}
        assert not interrupted.stderr.read()
        with sqlite3.connect(db) as sql:
            assert sql.execute("""SELECT count(*) FROM flows_attempts WHERE run_id = 'cancelled'
                AND state = 'running'""").fetchone() == (2,)
    finally:
        if interrupted.poll() is None:
            interrupted.kill()
            interrupted.wait(5)
        interrupted.stdout.close()
        interrupted.stderr.close()

print("Parallel workflows passed live overlap, completion-driven admission, agent caps, SIGKILL recovery, and joined cancellation.")
