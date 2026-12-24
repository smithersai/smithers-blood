"""Verify forked Blood workflows replay only receipts copied into their own run."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def command(args, body=None, *, error=None):
    result = subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def step(name, action, after=(), value=None, **fields):
    return {"node": {"id": name, "kind": "step", "dependsOn": list(after), "priority": 0},
            "action": action, "input": value, **fields}


with tempfile.TemporaryDirectory(prefix="blood-native-fork-") as directory:
    root = Path(directory)
    state = root / "state.sqlite"
    observations = root / "observations"
    observations.mkdir()
    command(["database", "migrate", "--state", state, "--json", "--time-travel"])

    def workflow(run, definition):
        return command(["workflow-example", state, observations],
                       {"runId": run, "hostId": "fixture", "definition": definition})

    def travel(verb, data, **options):
        return command(["time-travel", verb, "--state", state, "--json"], data, **options)

    def fork(parent, seq, *, edit=None, rebind=None, error=None):
        request = {"runId": parent, "frame": {"seq": seq, "lineageId": parent}}
        if edit is not None:
            request["override"] = edit
        if rebind is not None:
            request["rebinding"] = rebind
        return travel("create-root-fork", request, error=error)

    def receipts(run):
        with sqlite3.connect(state) as sql:
            return sql.execute("""SELECT seq,json_extract(payload_json,'$.stepKeyDigest') FROM flows_journal_events
              WHERE run_id=? AND event_type='flows.engine.attempt-finished' ORDER BY seq""", (run,)).fetchall()

    def hits(action):
        return len(list(observations.glob(f"*-{action}")))

    name = "native-source"
    definition = {"name": "NativeFork", "steps": [step("first", "echo-input", value="original"),
                                                 step("downstream", "summarize", after=["first"])]}
    expected_source = {"status": "completed", "outputs": [
        {"id": "first", "value": "original"},
        {"id": "downstream", "value": [{"id": "first", "value": "original"}]},
    ]}
    assert workflow(name, definition) == expected_source
    assert (hits("echo-input"), hits("summarize")) == (1, 1)
    (first_cut, first_key), (_, downstream_key) = receipts(name)
    assert first_key != downstream_key
    assert fork(name, first_cut, rebind={"payload": False}, error="invalid") is None

    edited = {"edited": True}
    child = fork(name, first_cut, edit={"stepKeyDigest": first_key, "result": edited})["runId"]
    inherited = travel("state-at", {"runId": child, "frame": {"seq": 0, "lineageId": child}})
    assert inherited["state"]["forkKeyRunIds"] == [name]
    assert "result" not in inherited["state"]
    expected_fork = {"status": "completed", "outputs": [
        {"id": "first", "value": edited},
        {"id": "downstream", "value": [{"id": "first", "value": edited}]},
    ]}
    assert workflow(child, definition) == expected_fork
    assert workflow(child, definition) == expected_fork
    assert (hits("echo-input"), hits("summarize")) == (1, 2)
    child_cut, child_key = receipts(child)[-1]
    assert child_key != downstream_key
    with sqlite3.connect(state) as sql:
        copied = sql.execute("SELECT outcome_json FROM flows_attempts WHERE run_id=? AND step_key_digest=?",
                             (child, first_key)).fetchone()
        assert json.loads(copied[0]) == edited
        original = sql.execute("SELECT outcome_json FROM flows_attempts WHERE run_id=? AND step_key_digest=?",
                               (name, first_key)).fetchone()
        assert json.loads(original[0]) == "original"
        row = sql.execute("SELECT state_json FROM flows_runs WHERE run_id=?", (child,)).fetchone()
        assert json.loads(row[0])["forkKeyRunIds"] == [name]

    grandchild = fork(child, child_cut)["runId"]
    drained = command(["workflow-drain", state, observations], {"hostId": "fixture"})
    assert drained == {"runs": [{"runId": grandchild, "reason": "pending", "status": "completed"}], "scanned": 1}
    assert workflow(grandchild, definition) == expected_fork
    assert (hits("echo-input"), hits("summarize")) == (1, 2)
    with sqlite3.connect(state) as sql:
        assert json.loads(sql.execute("SELECT state_json FROM flows_runs WHERE run_id=?", (grandchild,)).fetchone()[0])[
            "forkKeyRunIds"] == [child, name]

    parallel = {"name": "ParallelNativeFork", "concurrency": {"steps": 2, "agents": 1},
                "steps": [step("a", "count-lines", value="one"),
                          step("b", "echo-input", value="parallel")]}
    parallel_result = workflow("parallel-source", parallel)
    parallel_cut = max(seq for seq, _ in receipts("parallel-source"))
    recorded_counts = (hits("count-lines"), hits("echo-input"))
    parallel_fork = fork("parallel-source", parallel_cut)["runId"]
    assert workflow(parallel_fork, parallel) == parallel_result
    assert (hits("count-lines"), hits("echo-input")) == recorded_counts

    masked = {"name": "ProtectedNativeFork", "steps": [step("past", "echo-input", value={"password": "fixture-dummy"})]}
    assert workflow("masked-source", masked)["status"] == "completed"
    assert fork("masked-source", 0, error="decode_failed") is None

print("Verified serial, parallel, and fork-of-fork Blood replay without reading parent attempts.")
