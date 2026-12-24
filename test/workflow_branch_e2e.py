"""Choose a branch from durable action output and replay it after a process restart."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
previous = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else binary
fixtures = Path(__file__).with_name("fixtures")
host = "branch-host"


def step(id_, action, input_, depends=(), **properties):
    return {"node": {"id": id_, "kind": "step", "priority": 0, "dependsOn": list(depends)},
            "action": action, "input": input_, **properties}


def definition(text):
    return {"name": "BranchTest", "concurrency": {"steps": 4}, "steps": [
        step("predicate", "count-lines", text),
        step("publish", "publish-external", None, ["predicate"], when={"step": "predicate", "equals": 1.0, "negate": True}),
        step("wait", "system/wait-for", {"name": "approval"}, ["predicate"], when={"step": "predicate", "equals": 1}),
        step("offshoot", "summarize", None, ["publish"]),
        step("join", "summarize", None, ["wait", "offshoot"], allowSkippedDependencies=True),
    ]}


def call(args, body, error=None):
    result = subprocess.run(args, input=json.dumps(body).encode(), capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr.decode().startswith(error), result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-workflow-branch-") as scratch:
    home = Path(scratch).resolve()
    state = home / "state.sqlite"
    observations = home / "observations"
    observations.mkdir()
    with sqlite3.connect(state) as db:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            db.executescript((fixtures / fixture).read_text())

    def run(id_, plan=None, program=binary, error=None):
        request = {"runId": id_, "hostId": host}
        if plan is not None:
            request["definition"] = plan
        return call([program, "workflow-example", state, observations], request, error)

    assert run("old", {"name": "BranchTest", "steps": [step("oldwait", "system/wait-for", {"name": "oldwait"})]},
               program=previous)["status"] == "suspended"
    assert run("old")["status"] == "suspended"

    parked = run("yes", definition("one"))
    assert parked["status"] == "suspended"
    assert parked["skippedSteps"] == ["publish"]
    assert parked["outputs"] == [{"id": "predicate", "value": 1}]
    assert run("yes") == parked
    assert not any(name.name.endswith("publish-external") for name in observations.iterdir())
    with sqlite3.connect(state) as db:
        assert db.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'yes'").fetchone() == (1,)
        assert db.execute("""SELECT count(*) FROM flows_journal_events
            WHERE run_id = 'yes' AND event_type = 'flows.time-travel.effect-boundary'""").fetchone() == (0,)

    signal = call([binary, "deferred", "signal", "--state", state, "--json"],
                  {"token": parked["waitingToken"], "value": {"approved": True}})
    assert signal["_tag"] == "Completed"
    resolved = run("yes")
    assert resolved == {"status": "completed", "skippedSteps": ["publish", "offshoot"], "outputs": [
        {"id": "predicate", "value": 1}, {"id": "wait", "value": {"approved": True}},
        {"id": "join", "value": [{"id": "wait", "value": {"approved": True}}]},
    ]}
    assert run("yes") == resolved
    with sqlite3.connect(state) as db:
        assert db.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'yes'").fetchone() == (2,)

    other = run("no", definition("one\ntwo"))
    assert other["status"] == "completed" and other["skippedSteps"] == ["wait"]
    assert other["outputs"][1]["id"] == "publish" and other["outputs"][-1]["value"][0]["id"] == "offshoot"
    assert sum(name.name.endswith("publish-external") for name in observations.iterdir()) == 1
    assert run("no") == other
    assert sum(name.name.endswith("publish-external") for name in observations.iterdir()) == 1

    empty_join = {"name": "BranchTest", "steps": [
        step("predicate", "count-lines", "one"),
        step("absent", "summarize", None, ["predicate"], when={"step": "predicate", "equals": 2}),
        step("ignored", "publish-external", None, ["absent"], allowSkippedDependencies=True),
        step("negated", "publish-external", None, ["absent"], when={"step": "absent", "equals": None, "negate": True}),
    ]}
    skipped = run("empty-join", empty_join)
    assert skipped == {"status": "completed", "outputs": [{"id": "predicate", "value": 1}],
                       "skippedSteps": ["absent", "ignored", "negated"]}
    invalid = definition("one")
    invalid["steps"][1]["when"]["step"] = "outside"
    run("invalid", invalid, error="branch_request_invalid missing_source")
    with sqlite3.connect(state) as db:
        assert db.execute("SELECT count(*) FROM flows_runs WHERE run_id='invalid'").fetchone() == (0,)

print("Native branch selection passed guarded effects, skipped propagation, joins, and database restart.")
