"""Exercise commit-ordered decisions and cancellation under real SQLite workers."""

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
host = "race-fixture"
cause = {"reasons": [{"_tag": "Fail", "error": {"_tag": "InvalidBuildInput"}}]}


def step(id_, action, payload, needs=()):
    return {"node": {"id": id_, "kind": "step", "dependsOn": list(needs), "priority": 0},
            "action": action, "input": payload}


def racer(name, action, payload):
    return {"name": name, "child": {"definition": {
        "name": "RaceMember", "steps": [step(name, action, payload)],
    }, "payload": None}}


def plan(run, members, mode="race", count=1, *, trailing=()):
    return {"runId": run, "hostId": host, "definition": {"name": "RaceExample", "steps": [
        step("join", "system/race", {"members": members, "mode": mode, "count": count}), *trailing,
    ]}}


def call(command, request=None, *, error=None):
    proc = subprocess.run(command, input=json.dumps(request).encode() if request is not None else None,
                          capture_output=True, timeout=24)
    if error is not None:
        assert proc.returncode == 1 and not proc.stdout and proc.stderr == error.encode() + b"\n", proc
        return
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def read(query, *params):
    with sqlite3.connect(db) as sql:
        return sql.execute(query, params).fetchall()


def run(run_id, *, error=None, **metadata):
    return call(drive, {"runId": run_id, "hostId": host, **metadata}, error=error)


def members(run_id):
    return dict(read("SELECT member_name, child_id FROM flows_blood_race_members WHERE parent_id=?", run_id))


def evidence(run_id):
    rows = read("SELECT result_json FROM flows_blood_races WHERE parent_id=?", run_id)
    assert len(rows) == 1, rows
    return json.loads(rows[0][0]) if rows[0][0] is not None else None


def wake(run_id):
    return call([binary, "workflow-next-wake", run_id, "--state", db, "--json"])


def cancel_run(run_id):
    assert call([binary, "runs", "cancel", run_id, "--state", db, "--json"])["_tag"] == "CancelRequested"


with tempfile.TemporaryDirectory(prefix="blood-race-") as scratch:
    home = Path(scratch).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for file in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                     "journal_consensus_v6.sql", "deferred_store.sql"):
            sql.executescript((fixtures / file).read_text())
    drive = [binary, "workflow-example", db, observations]
    drain = [binary, "workflow-drain", db, observations]
    ready = [binary, "workflow-ready", "--state", db, "--json"]
    signal = [binary, "deferred", "signal", "--state", db, "--json"]

    call(drive, plan("invalid", [racer("same", "count-lines", "a"), racer("same", "count-lines", "b")]),
         error="invalid_definition")
    call(drive, plan("invalid", [racer("only", "count-lines", "")], "quorum", 2), error="invalid_definition")
    call(drive, plan("invalid", [racer("unknown", "undefined", None)]), error="unknown_action")
    assert read("SELECT count(*) FROM flows_runs") == [(0,)]

    first = plan("first-commit", [racer("A", "count-lines", "late"), racer("Z", "fail", None)])
    parked = call(drive, first)
    ids = members("first-commit")
    assert parked["status"] == "suspended" and parked["waitingToken"] not in ids.values()
    assert wake("first-commit") is None
    assert run(ids["Z"])["cause"] == cause
    assert run(ids["A"])["status"] == "completed"
    revisions = dict(read("SELECT member_name, terminal_revision FROM flows_blood_race_members WHERE parent_id=?", "first-commit"))
    assert revisions["Z"] < revisions["A"]
    # Moving the terminal timestamp does not move its retained transaction sequence.
    with sqlite3.connect(db) as sql:
        sql.execute("UPDATE flows_runs SET finished_at_ms=finished_at_ms+100000 WHERE run_id=?", (ids["Z"],))
    assert isinstance(wake("first-commit"), int)
    assert call(ready, {})["runs"] == [{"runId": "first-commit", "reason": "race"}]
    assert run("first-commit") == {"status": "failed", "failedStep": "join", "outputs": [], "cause": cause}
    assert evidence("first-commit") == {"outcome": "failure", "value": cause, "decided": ["Z"]}

    rolled_launch = plan("launch-rollback", [racer("left", "count-lines", "left"),
                                              racer("right", "count-lines", "right")])
    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER refuse_second_member BEFORE INSERT ON flows_blood_race_members
                       WHEN NEW.parent_id='launch-rollback' AND NEW.member_name='right'
                       BEGIN SELECT RAISE(ABORT, 'fixture rejected the second member'); END""")
    call(drive, rolled_launch, error="constraint")
    assert read("SELECT race_id FROM flows_blood_races WHERE parent_id='launch-rollback'") == []
    assert read("SELECT child_id FROM flows_blood_child_receipts WHERE parent_id='launch-rollback'") == []
    assert read("SELECT run_id FROM flows_runs WHERE parent_run_id='launch-rollback'") == []
    with sqlite3.connect(db) as sql:
        sql.execute("DROP TRIGGER refuse_second_member")
    assert run("launch-rollback")["status"] == "suspended"
    concurrent_ids = members("launch-rollback")
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(run, concurrent_ids.values()))
    assert all(result["status"] == "completed" for result in results)
    winner = read("""SELECT member_name FROM flows_blood_race_members
        WHERE parent_id='launch-rollback' ORDER BY terminal_revision LIMIT 1""")[0][0]
    assert run("launch-rollback")["outputs"][0]["value"] == [{"id": winner, "value": 1}]
    assert evidence("launch-rollback")["decided"] == [winner]

    # A timeout is a typed loser. It must not quarantine the parent or
    # close an any race while another member can still succeed.
    review_any = plan("review-any", [
        racer("ask", "system/human-task", {"name": "gate", "kind": "confirm", "prompt": "Proceed?", "timeoutMs": 0}),
        racer("later", "count-lines", "one\ntwo"),
    ], "any")
    assert call(drive, review_any)["status"] == "suspended"
    ids = members("review-any")
    lost = run(ids["ask"])
    assert lost["status"] == "failed" and lost["cause"]["_tag"] == "@smthrs/flow/HumanTaskFailed", lost
    assert lost["cause"]["code"] == "timeout"
    assert run("review-any")["status"] == "suspended" and evidence("review-any") is None
    assert run(ids["later"])["status"] == "completed"
    expected = {"status": "completed", "outputs": [{"id": "join", "value": [{"id": "later", "value": 2}]}]}
    assert run("review-any") == call(drive, review_any) == expected
    assert evidence("review-any")["decided"] == ["ask", "later"]

    any_ = plan("any", [
        racer("error", "fail", None),
        racer("green", "system/wait-for", {"name": "green"}),
        racer("red", "system/wait-for", {"name": "red"}),
    ], "any")
    call(drive, any_)
    ids = members("any")
    green = run(ids["green"])["waitingToken"]
    run(ids["red"])
    assert run(ids["error"])["cause"] == cause
    assert run("any")["status"] == "suspended" and evidence("any") is None
    assert wake("any") is None and call(ready, {})["runs"] == []
    assert call(signal, {"token": green, "value": {"ok": True}})["_tag"] == "Completed"
    assert call(drain, {"hostId": host})["runs"] == [{"runId": ids["green"], "reason": "event", "status": "completed"}]
    assert run("any")["outputs"] == [{"id": "join", "value": [{"id": "green", "value": {"ok": True}}]}]
    assert evidence("any")["decided"] == ["error", "green"]
    assert call(drain, {"hostId": host})["runs"] == [{"runId": ids["red"], "reason": "cancel", "status": "cancelled"}]

    quorum = plan("quorum", [racer("A", "count-lines", "one"), racer("B", "count-lines", "a\nb"),
                              racer("excess", "count-lines", "unused")], "quorum", 2)
    call(drive, quorum)
    ids = members("quorum")
    run(ids["B"])
    assert run("quorum")["status"] == "suspended"
    run(ids["A"])
    assert run("quorum")["outputs"] == [{"id": "join", "value": {
        "A": [{"id": "A", "value": 1}], "B": [{"id": "B", "value": 2}],
    }}]
    assert evidence("quorum")["decided"] == ["B", "A"]
    assert call(drain, {"hostId": host})["runs"] == [{"runId": ids["excess"], "reason": "cancel", "status": "cancelled"}]
    assert not any(p.read_text() == "excess" for p in observations.iterdir())

    impossible = plan("impossible", [racer("a", "fail", None), racer("b", "fail", None),
                                      racer("spare", "count-lines", "unused")], "quorum", 2)
    call(drive, impossible)
    ids = members("impossible")
    run(ids["b"])
    assert run("impossible")["status"] == "suspended"
    run(ids["a"])
    assert run("impossible")["cause"] == cause
    assert evidence("impossible")["decided"] == ["b", "a"]
    assert run(ids["spare"])["status"] == "cancelled"

    rolled = plan("decision-rollback", [racer("winner", "count-lines", "win"), racer("loser", "count-lines", "lose")])
    call(drive, rolled)
    ids = members("decision-rollback")
    run(ids["winner"])
    with sqlite3.connect(db) as sql:
        sql.execute("""CREATE TRIGGER refuse_loser_cancel BEFORE UPDATE OF cancel_requested_at_ms ON flows_runs
                       WHEN NEW.parent_run_id='decision-rollback'
                       BEGIN SELECT RAISE(ABORT,'fixture rejected cancellation'); END""")
    run("decision-rollback", error="constraint")
    assert evidence("decision-rollback") is None
    assert read("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id=?", ids["loser"]) == [(None,)]
    assert read("SELECT status FROM flows_blood_child_receipts WHERE child_id=?", ids["winner"]) == [(None,)]
    with sqlite3.connect(db) as sql:
        sql.execute("DROP TRIGGER refuse_loser_cancel")
    assert run("decision-rollback")["status"] == "completed"
    assert evidence("decision-rollback")["decided"] == ["winner"]
    assert run(ids["loser"])["status"] == "cancelled"

    corrupt = plan("missing", [racer("gone", "count-lines", "gone"), racer("cancelled", "count-lines", "unused")])
    call(drive, corrupt)
    ids = members("missing")
    with sqlite3.connect(db) as sql:
        sql.execute("DELETE FROM flows_runs WHERE run_id=?", (ids["gone"],))
    assert isinstance(wake("missing"), int)
    run("missing", error="invalid_result")
    assert evidence("missing")["fault"] == "missing_open_run"
    assert evidence("missing")["faultMember"] == "gone"
    assert wake("missing") is None
    assert run(ids["cancelled"])["status"] == "cancelled"

    killed = plan("replayed", [racer("done", "count-lines", "done"), racer("never", "count-lines", "unused")],
                  trailing=[step("post-join", "summarize", None, ("join",))])
    call(drive, killed)
    ids = members("replayed")
    run(ids["done"])
    with subprocess.Popen(drive + ["--pause"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc:
        proc.stdin.write(json.dumps({"runId": "replayed", "hostId": host}).encode())
        proc.stdin.close()
        try:
            deadline = time.monotonic() + 10
            while not read("SELECT run_id FROM flows_attempts WHERE run_id='replayed' AND state='running'"):
                assert proc.poll() is None and time.monotonic() < deadline
                time.sleep(0.02)
            assert evidence("replayed")["decided"] == ["done"]
            owner = read("SELECT owner_host_id,owner_pid,owner_nonce FROM flows_runs WHERE run_id='replayed'")[0]
            assert owner[1] == proc.pid
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
    with sqlite3.connect(db) as sql:
        sql.execute("DELETE FROM flows_attempts WHERE run_id=?", (ids["done"],))
        sql.execute("DELETE FROM flows_runs WHERE run_id=?", (ids["done"],))
    res = run("replayed", evidence={"kind": "same-host-pid-dead", "checkedAtMs": time.time_ns() // 1000000,
                                    "expectedOwner": {"hostId": owner[0], "pid": owner[1], "nonce": owner[2]}})
    assert res["outputs"][0] == {"id": "join", "value": [{"id": "done", "value": 1}]}
    assert run(ids["never"])["status"] == "cancelled"
    assert not any(p.read_text() == "never" for p in observations.iterdir())

    parent_cancel = plan("cancel-parent", [racer("a", "system/wait-for", {"name": "a"}),
                                          racer("b", "system/wait-for", {"name": "b"})], "any")
    call(drive, parent_cancel)
    ids = members("cancel-parent")
    for id_ in ids.values():
        assert run(id_)["status"] == "suspended"
    cancel_run("cancel-parent")
    assert run("cancel-parent")["status"] == "cancelled"
    assert evidence("cancel-parent") is None
    assert {row["runId"] for row in call(drain, {"hostId": host})["runs"]} == set(ids.values())
    assert set(read("SELECT status FROM flows_runs WHERE parent_run_id='cancel-parent'")) == {("cancelled",)}

print("Workflow race passed commit ordering, any, quorum, cancellation rollback, missing evidence, and killed-worker replay.")
