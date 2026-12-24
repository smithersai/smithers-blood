"""Drive JSON value references through each native workflow dispatch path."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host_id = "references"


def step(label, action, payload=None, *, needs=(), binding=None, **extra):
    source = {"node": {"id": label, "kind": "step", "dependsOn": list(needs), "priority": 0},
              "action": action, "input": payload, **extra}
    if binding is not None:
        source["inputFrom"] = {"from": binding[0], "path": list(binding[1])}
    return source


def request(run, steps, *, concurrency=1, **extra):
    return {"runId": run, "hostId": host_id, "definition": {"name": "References", "steps": steps,
            "concurrency": {"steps": concurrency}}, **extra}


def call(command, input_, *, error=None):
    reply = subprocess.run(command, input=json.dumps(input_).encode(), capture_output=True, timeout=24)
    if error is not None:
        assert reply.returncode == 1 and not reply.stdout and reply.stderr == error.encode() + b"\n", reply
        return
    assert reply.returncode == 0 and not reply.stderr, reply
    return json.loads(reply.stdout)


def read(query, *params):
    with sqlite3.connect(db) as sql:
        return sql.execute(query, params).fetchall()


with tempfile.TemporaryDirectory(prefix="blood-reference-") as directory:
    root = Path(directory).resolve()
    observations = root / "observations"
    observations.mkdir()
    db = root / "state.sqlite"
    with sqlite3.connect(db) as sql:
        for name in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                     "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / name).read_text())
    drive = [binary, "workflow-example", db, observations]
    payload = {"files": ["build\nlog", None], "__proto__": {"notes": "root-local"}}

    unspecified = step("echo", "echo-input", binding=("source", ("files", "0")))
    call(drive, request("undeclared", [step("source", "system/input"), unspecified], payload=payload),
         error="unresolved_reference")
    invalid = step("echo", "echo-input", "literal", needs=("source",), binding=("source", ("files", "0")))
    call(drive, request("conflicting", [step("source", "system/input"), invalid], payload=payload),
         error="invalid_definition")
    excessive = step("echo", "echo-input", needs=("source",), binding=("source", ["value"] * 129))
    call(drive, request("too-deep", [step("source", "system/input"), excessive], payload=payload),
         error="invalid_definition")
    assert read("SELECT count(*) FROM flows_runs") == [(0,)]

    serial = request("serial", [
        step("source", "system/input"),
        step("lines", "count-lines", needs=("source",), binding=("source", ("files", "0"))),
        step("none", "echo-input", needs=("source",), binding=("source", ("files", "1"))),
        step("notes", "echo-input", needs=("source",), binding=("source", ("__proto__", "notes"))),
    ], payload=payload)
    observed = call(drive, serial)
    assert observed == {"status": "completed", "outputs": [
        {"id": "source", "value": payload}, {"id": "lines", "value": 2}, {"id": "none", "value": None},
        {"id": "notes", "value": "root-local"},
    ]}
    attempts = read("SELECT step_key_digest, attempt FROM flows_attempts WHERE run_id=? ORDER BY step_key_digest", "serial")
    assert call(drive, {"runId": "serial", "hostId": host_id}) == observed
    assert read("SELECT step_key_digest, attempt FROM flows_attempts WHERE run_id=? ORDER BY step_key_digest", "serial") == attempts

    absent = request("missing", [
        step("source", "system/input"),
        step("own", "echo-input", needs=("source",), binding=("source", ("constructor",))),
    ], payload=payload)
    call(drive, absent, error="unresolved_reference")
    assert read("SELECT waiting_reason, owner_pid FROM flows_runs WHERE run_id='missing'") == [("quarantine", None)]
    assert read("SELECT count(*) FROM flows_attempts WHERE run_id='missing'") == [(0,)]

    skipped = request("skipped", [
        step("choose", "system/input"),
        step("skip", "echo-input", 4, needs=("choose",), when={"step": "choose", "equals": True}),
        step("dependent", "echo-input", needs=("choose", "skip"), binding=("skip", ()), allowSkippedDependencies=True),
    ], payload=False)
    assert call(drive, skipped) == {"status": "completed", "outputs": [{"id": "choose", "value": False}],
                                   "skippedSteps": ["skip", "dependent"]}
    assert read("SELECT count(*) FROM flows_attempts WHERE run_id='skipped'") == [(0,)]

    streaming = request("stream", [
        step("source", "echo-input", payload),
        step("arraySize", "echo-input", needs=("source",), binding=("source", ("files", "length"))),
        step("copy", "echo-input", needs=("source",), binding=("source", ())),
    ], concurrency=4)
    assert call(drive, streaming) == {"status": "completed", "outputs": [
        {"id": "source", "value": payload}, {"id": "arraySize", "value": 2}, {"id": "copy", "value": payload},
    ]}

    bindings = [
        {"at": ["雪", "1"], "from": "source", "path": ["files", "0"]},
        {"at": ["__proto__", "field"], "from": "source", "path": ["__proto__", "notes"]},
        {"at": ["雪", "0"], "from": "source", "path": ["files", "1"]},
        {"at": ["01"], "from": "extra", "path": []},
    ]
    template = {"雪": [None, None], "__proto__": {"field": None}, "01": None,
                "\u0000/🚀": [-0.0, "\n", "null", "\u2028"], "static": None}
    expected = {**template, "雪": [None, "build\nlog"], "__proto__": {"field": "root-local"}, "01": {"value": 7}}
    for parallelism in (1, 4):
        run = f"bindings-{parallelism}"
        submission = request(run, [
            step("source", "echo-input", payload), step("extra", "echo-input", {"value": 7}),
            step("format", "echo-input", template, needs=("source", "extra"), inputBindings=bindings),
        ], concurrency=parallelism)
        observed = call(drive, submission)
        assert observed["outputs"][-1] == {"id": "format", "value": expected}
        unchanged = read("SELECT count(*) FROM flows_attempts WHERE run_id=?", run)
        assert unchanged == [(3,)]
        assert call(drive, {"runId": run, "hostId": host_id}) == observed
        assert read("SELECT count(*) FROM flows_attempts WHERE run_id=?", run) == unchanged

    invalid_targets = [
        [{"at": [], "from": "source", "path": []}],
        [{"at": ["雪", "01"], "from": "source", "path": []}],
        [{"at": ["\u0000/🚀", "2"], "from": "source", "path": []}],
        [{"at": ["missing"], "from": "source", "path": []}],
        [bindings[0], bindings[0]],
        [bindings[0]] * 257,
    ]
    for case in invalid_targets:
        call(drive, request("invalid-template", [
            step("source", "echo-input", payload),
            step("format", "echo-input", template, needs=("source",), inputBindings=case),
        ]), error="invalid_definition")
    assert read("SELECT count(*) FROM flows_runs WHERE run_id='invalid-template'") == [(0,)]

    missing_leaf = request("missing-binding", [
        step("source", "system/input"),
        step("format", "echo-input", [None], needs=("source",),
             inputBindings=[{"at": ["0"], "from": "source", "path": ["missing"]}]),
    ], payload=payload)
    call(drive, missing_leaf, error="unresolved_reference")
    assert read("SELECT waiting_reason FROM flows_runs WHERE run_id='missing-binding'") == [("quarantine",)]
    assert read("SELECT count(*) FROM flows_attempts WHERE run_id='missing-binding'") == [(0,)]

    large = "z" * 750000
    expanded = request("binding-overflow", [
        step("source", "system/input"),
        step("format", "echo-input", [None, None, None], needs=("source",),
             inputBindings=[{"at": [str(index)], "from": "source", "path": []} for index in range(3)]),
    ], payload=large)
    call(drive, expanded, error="output_limit")
    assert read("SELECT count(*) FROM flows_attempts WHERE run_id='binding-overflow'") == [(0,)]

    batch = request("parallel", [
        step("source", "system/input"),
        step("first", "echo-input", {"data": None}, needs=("source",),
             inputBindings=[{"at": ["data"], "from": "source", "path": ["files", "0"]}]),
        step("second", "echo-input", needs=("source",), binding=("source", ("files", "1"))),
        step("hold", "system/wait-for", {"name": "release"}, needs=("first", "second")),
    ], concurrency=4, payload=payload)
    parked = call(drive, batch)
    assert parked["status"] == "suspended" and parked["outputs"][-2:] == [
        {"id": "first", "value": {"data": "build\nlog"}}, {"id": "second", "value": None},
    ]
    signaled = call([binary, "deferred", "signal", "--state", db, "--json"],
                    {"token": parked["waitingToken"], "value": "released"})
    assert signaled["_tag"] == "Completed"
    assert call(drive, {"runId": "parallel", "hostId": host_id}) == {
        "status": "completed", "outputs": parked["outputs"] + [{"id": "hold", "value": "released"}],
    }

print("Workflow references passed nested materialization, serial and parallel dispatch, replay, quarantine, and byte-budget checks.")
