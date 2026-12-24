"""Project cancellation attribution from a pinned SQLite ancestry and journal stream."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")


def summary(db, id_, error=None):
    result = subprocess.run([binary, "control", "summary", id_, "--state", db, "--json"],
                            capture_output=True, timeout=18)
    if error:
        assert result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == error, result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


operator = {"id": "operator", "kind": "user", "stampedAt": 12.25}
with tempfile.TemporaryDirectory(prefix="blood-control-attribution-") as scratch:
    root = Path(scratch).resolve()
    db = root / "state.sqlite"
    with sqlite3.connect(db) as writer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql"):
            writer.executescript((fixtures / fixture).read_text())
        writer.execute("CREATE TABLE flows_run_parents (seq INTEGER PRIMARY KEY, parent_id TEXT, child_id TEXT)")

        def row(id_, parent=None, requested=None):
            writer.execute("""INSERT INTO flows_runs
                (run_id,status,created_at_ms,finished_at_ms,parent_run_id,state_json,cancel_requested_at_ms)
                VALUES (?,'cancelled',1,100,?,?,?)""",
                           (id_, parent, json.dumps({"flowName": "Evidence"}), requested))

        def event(id_, seq, at, event_type, payload):
            writer.execute("INSERT INTO flows_journal_events VALUES (?,?,?,?,?,?,?,?,?)",
                           (id_, seq, f"{id_}/{seq}", "fixture", seq, at, event_type, json.dumps(payload), "{}"))

        def asked(id_, seq, at, details):
            event(id_, seq, at, "control.run.cancel-requested", details)

        def ended(id_, seq, details):
            event(id_, seq, 99, "flows.engine.interrupted", details)

        row("direct", requested=53)
        asked("direct", 0, 50, {"principal": operator, "reason": "stop release"})
        asked("direct", 1, 55, {"principal": {"id": "repeat", "kind": "internal", "stampedAt": 0}})
        row("latest-parent", requested=33)
        row("middle", requested=60)
        writer.execute("INSERT INTO flows_run_parents VALUES (1,'direct','middle'),(2,'latest-parent','middle')")
        row("child", "middle", 72)
        writer.execute("INSERT INTO flows_run_parents VALUES (3,'latest-parent','child')")
        ended("child", 0, {"outcome": "cancelled", "interruptedAtMs": 65.25})
        row("early", "middle", 40)
        row("closer-earlier", "direct", 45)
        row("grandchild-before-request", "closer-earlier", 75)
        row("own", "middle")
        asked("own", 0, 93, {"reason": "explicit child"})
        row("cycle-a", "cycle-b", 80)
        row("cycle-b", "cycle-a", 70)
        row("journal-only")
        ended("journal-only", 0, {"outcome": "fenced", "interruptedAtMs": 500})
        ended("journal-only", 1, {"outcome": "cancelled", "interruptedAtMs": 62.25})
        ended("journal-only", 2, {"outcome": "cancelled"})
        row("no-evidence")
        ended("no-evidence", 0, {"outcome": "fenced", "interruptedAtMs": 500})
        row("malformed")
        asked("malformed", 0, 0, {"principal": "not a principal object"})
        row("too-many")
        for index in range(257):
            ended("too-many", index, {"outcome": "fenced"})

    def cancel(id_):
        return summary(db, id_)["cancellation"]

    assert cancel("direct") == {"requestedAt": 50, "source": "control", "principal": operator, "reason": "stop release"}
    assert cancel("middle") == {"requestedAt": 60, "source": "cascade", "cascadedFrom": "direct",
                                "principal": operator, "reason": "stop release"}
    assert cancel("child") == {"requestedAt": 72, "source": "cascade", "cascadedFrom": "middle",
                               "principal": operator, "reason": "stop release"}
    assert cancel("early") == {"requestedAt": 40, "source": "engine"}
    assert cancel("grandchild-before-request") == {"requestedAt": 75, "source": "cascade", "cascadedFrom": "closer-earlier"}
    assert cancel("own") == {"requestedAt": 93, "source": "control", "reason": "explicit child"}
    assert cancel("cycle-a") == {"requestedAt": 80, "source": "cascade", "cascadedFrom": "cycle-b"}
    assert cancel("journal-only") == {"requestedAt": 0, "source": "engine"}
    assert "cancellation" not in summary(db, "no-evidence")
    summary(db, "malformed", error="decode_failed")
    summary(db, "too-many", error="control_evidence_limit")

    def submit(id_, principal, reason=None, error=None):
        result = subprocess.run([binary, "control", "cancel", id_, "--state", db, "--json"],
                                input=json.dumps({"principal": principal, "reason": reason}).encode(),
                                capture_output=True, timeout=18)
        if error:
            assert result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == error, result
            return
        assert result.returncode == 0 and not result.stderr, result
        return json.loads(result.stdout)

    with sqlite3.connect(db) as writer:
        writer.executescript((fixtures / "journal_consensus_v6.sql").read_text())
        writer.executescript((fixtures / "deferred_store.sql").read_text())
        writer.executemany("""INSERT INTO flows_runs
            (run_id, status, created_at_ms, state_json, cancel_requested_at_ms)
            VALUES (?, 'pending', 1, '{"flowName":"Attribution"}', ?)""",
                           [("race", None), ("anonymous-first", 0), ("rollback", None)])
        writer.execute("""CREATE TRIGGER refuse_attributed_cancel BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'rollback' AND NEW.event_type = 'control.run.cancel-requested'
            BEGIN SELECT RAISE(ABORT, 'journal failure'); END""")
        before = writer.execute("SELECT revision FROM flows_run_source WHERE singleton = 1").fetchone()

    submit("rollback", {"id": "operator", "kind": "local"}, "test", error="persistence_failed")
    with sqlite3.connect(db) as writer:
        assert writer.execute("SELECT revision FROM flows_run_source WHERE singleton = 1").fetchone() == before
        assert writer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'rollback'").fetchone() == (None,)
        assert writer.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = 'rollback'").fetchone() == (0,)
        writer.execute("DROP TRIGGER refuse_attributed_cancel")
    assert submit("rollback", {"id": "operator", "kind": "local"})["_tag"] == "CancelRequested"

    def contender(index):
        return submit("race", {"id": f"operator-{index}", "kind": "local"}, f"reason-{index}")

    with ThreadPoolExecutor(max_workers=6) as pool:
        contenders = list(pool.map(contender, range(12)))
    first = next(index for index, value in enumerate(contenders) if value["_tag"] == "CancelRequested")
    assert sum(item["_tag"] == "CancelRequested" for item in contenders) == 1
    assert sum(item["_tag"] == "AlreadyRequested" for item in contenders) == 11
    at = contenders[first]["requestedAtMs"]
    assert all(item["requestedAtMs"] == at for item in contenders)
    assert cancel("race") == {"requestedAt": at, "source": "control", "reason": f"reason-{first}",
                               "principal": {"id": f"operator-{first}", "kind": "local", "stampedAt": at}}
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = 'race'").fetchone() == (1,)

    actor = {"id": "operator", "kind": "local"}
    assert submit("anonymous-first", actor) == {"_tag": "AlreadyRequested", "requestedAtMs": 0}
    assert cancel("anonymous-first") == {"requestedAt": 0, "source": "engine"}
    assert submit("direct", actor) == {"_tag": "Terminal", "status": "cancelled"}
    assert submit("unknown", actor) == {"_tag": "NotFound"}
    submit("unknown", {"id": "", "kind": "local"}, error="invalid_input")
    submit("unknown", actor, "a" * 4097, error="invalid_input")

    observations = root / "observations"
    observations.mkdir()
    start = subprocess.run([binary, "workflow-example", db, observations], input=json.dumps({
        "runId": "live-wait", "hostId": "cancel-fixture", "definition": {"name": "Approval", "steps": [
            {"node": {"id": "gate", "kind": "step", "priority": 0, "dependsOn": []},
             "action": "system/wait-for", "input": {"name": "gate"}},
        ]},
    }).encode(), capture_output=True, timeout=18)
    assert start.returncode == 0 and json.loads(start.stdout)["status"] == "suspended", start
    newly_cancelled = submit("live-wait", actor, "operator requested")
    assert newly_cancelled["_tag"] == "CancelRequested" and summary(db, "live-wait")["status"] == "parked"
    driven = subprocess.run([binary, "workflow-example", db, observations], input=json.dumps({
        "runId": "live-wait", "hostId": "cancel-fixture",
    }).encode(), capture_output=True, timeout=18)
    assert driven.returncode == 0 and json.loads(driven.stdout)["status"] == "cancelled", driven
    assert cancel("live-wait")["reason"] == "operator requested"

    legacy = root / "legacy.sqlite"
    with sqlite3.connect(legacy) as writer:
        writer.executescript((fixtures / "run_store_v1001.sql").read_text())
        writer.execute("""INSERT INTO flows_runs (run_id,status,created_at_ms,state_json,cancel_requested_at_ms)
            VALUES ('legacy','cancelled',0,'{"flowName":"Legacy"}',0)""")
    assert summary(legacy, "legacy")["cancellation"] == {"requestedAt": 0, "source": "engine"}

print("Control cancellation passed direct evidence, inherited causality, cycle handling, malformed data, legacy state, atomic write rollback, and concurrent operator requests.")
