"""Project cancellation attribution from a pinned SQLite ancestry and journal stream."""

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

    legacy = root / "legacy.sqlite"
    with sqlite3.connect(legacy) as writer:
        writer.executescript((fixtures / "run_store_v1001.sql").read_text())
        writer.execute("""INSERT INTO flows_runs (run_id,status,created_at_ms,state_json,cancel_requested_at_ms)
            VALUES ('legacy','cancelled',0,'{"flowName":"Legacy"}',0)""")
    assert summary(legacy, "legacy")["cancellation"] == {"requestedAt": 0, "source": "engine"}

print("Control cancellation passed direct evidence, inherited causality, cycle handling, malformed data, and the original SQLite schema.")
