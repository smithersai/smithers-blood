"""Exercise native pure success and typed failure through workflow execution."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def call(args, value=None, *, error=None):
    process = subprocess.run([binary, *args], input=json.dumps(value).encode() if value is not None else None,
                             capture_output=True, timeout=30)
    if error is not None:
        assert process.returncode == 1 and not process.stdout and process.stderr == error.encode() + b"\n", process
        return
    assert process.returncode == 0 and not process.stderr, process
    return json.loads(process.stdout)


def step(name, action, data=None, *, needs=(), **options):
    return {"node": {"id": name, "kind": "step", "dependsOn": list(needs), "priority": 0},
            "action": action, "input": data, **options}


def submit(run, steps):
    return {"runId": run, "hostId": "value-host", "definition": {"name": "Values", "steps": steps}}


with tempfile.TemporaryDirectory(prefix="blood-workflow-value-") as tmp:
    folder = Path(tmp)
    database = folder / "state.sqlite"
    drive = ["workflow-example", database, folder]
    call(["database", "migrate", "--state", database, "--json"])
    source = {"items": [None, False, {"snow": "雪"}], "__proto__": "own"}
    scalar = submit("pure-values", [
        step("source", "system/succeed", source),
        step("direct", "system/succeed", needs=("source",), inputFrom={"from": "source", "path": ["items", "0"]}),
        step("combine", "system/succeed", {"returned": None, "null": None}, needs=("source", "direct"),
             inputBindings=[{"at": ["returned"], "from": "source", "path": ["__proto__"]},
                            {"at": ["null"], "from": "direct"}]),
    ])
    expected = {"status": "completed", "outputs": [
        {"id": "source", "value": source}, {"id": "direct", "value": None},
        {"id": "combine", "value": {"returned": "own", "null": None}},
    ]}
    assert call(drive, scalar) == expected
    assert call(drive, {"runId": "pure-values", "hostId": "value-host"}) == expected

    failure = {"_tag": "Unsupported", "detail": [None, 4]}
    fail = submit("typed-failure", [
        step("source", "system/succeed", {"error": failure}),
        step("fail", "system/fail", needs=("source",), inputFrom={"from": "source", "path": ["error"]}),
        step("forbidden", "system/succeed", "unreachable", needs=("fail",)),
    ])
    failed = {"status": "failed", "outputs": [{"id": "source", "value": {"error": failure}}],
              "failedStep": "fail", "cause": {"reasons": [{"_tag": "Fail", "error": failure}]}}
    assert call(drive, fail) == failed
    assert call(drive, {"runId": "typed-failure", "hostId": "value-host"}) == failed

    protected = {"definition": {"name": "Protected", "steps": [step("fail", "system/fail", None)]}, "payload": None}
    recovery = {"name": "Recover", "steps": [step("caught", "system/input")]}
    caught = submit("recover-null", [
        step("catch", "system/catch", {"protected": protected, "recovery": recovery}),
    ])
    parked = call(drive, caught)
    assert parked["status"] == "suspended"
    assert call(drive, {"runId": parked["waitingToken"], "hostId": "value-host"})["cause"] == {
        "reasons": [{"_tag": "Fail", "error": None}],
    }
    next_wait = call(drive, {"runId": "recover-null", "hostId": "value-host"})
    assert next_wait["status"] == "suspended" and next_wait["waitingToken"] != parked["waitingToken"]
    assert call(drive, {"runId": next_wait["waitingToken"], "hostId": "value-host"})["outputs"] == [
        {"id": "caught", "value": None},
    ]
    assert call(drive, {"runId": "recover-null", "hostId": "value-host"}) == {
        "status": "completed", "outputs": [{"id": "catch", "value": [{"id": "caught", "value": None}]}],
    }

    with sqlite3.connect(database) as sql:
        assert sql.execute("SELECT count(*) FROM flows_attempts").fetchone() == (0,)
        assert sql.execute("SELECT count(*) FROM flows_journal_events WHERE event_type='flows.engine.attempt-started'").fetchone() == (0,)

print("Pure workflow nodes preserved values and typed failures across replay and durable catch without opening attempts.")
