"""Read Control summaries and attached wait trees through the normal SQLite adapter."""

import base64
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")


def command(db, run, error=None):
    result = subprocess.run([binary, "control", "summary", run, "--state", db, "--json"],
                            capture_output=True, timeout=18)
    if error:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr)["error"] == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def token(flow, run, name):
    return base64.urlsafe_b64encode(json.dumps([flow, run, name], ensure_ascii=False, separators=(",", ":"))
                                   .encode()).decode().rstrip("=")


with tempfile.TemporaryDirectory(prefix="blood-control-summary-") as scratch:
    db = Path(scratch).resolve() / "engine.sqlite"
    root = "launch-雪"
    with sqlite3.connect(db) as writer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql"):
            writer.executescript((fixtures / fixture).read_text())
        writer.executescript("""
            ALTER TABLE flows_runs ADD COLUMN execution_flow TEXT
                GENERATED ALWAYS AS (json_extract(state_json, '$.flowName')) VIRTUAL;
            ALTER TABLE flows_runs ADD COLUMN waiting_request TEXT;
            CREATE TABLE flows_run_parents (seq INTEGER PRIMARY KEY, parent_id TEXT, child_id TEXT);
            CREATE TABLE control_runs (run_id TEXT PRIMARY KEY, created_seq INTEGER, principal_id TEXT, principal_kind TEXT);
            CREATE TABLE control_run_resumes (run_id TEXT PRIMARY KEY, requested_seq INTEGER, requested_at_ms INTEGER);
        """)

        def row(run, state, *, status="pending", time=7, parent=None, lineage=None, index=None, reason=None, wait=None,
                request=None, finished=None):
            writer.execute("""INSERT INTO flows_runs
                (run_id, state_json, status, created_at_ms, parent_run_id, lineage_id, round_ordinal, waiting_reason,
                 waiting_token, waiting_request, finished_at_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (run, json.dumps(state), status, time, parent, lineage, index, reason, wait, request, finished))

        control = {"runId": root, "flowId": "Parent", "status": "accepted", "createdAt": 7, "updatedAt": 9,
                   "planDigest": "accepted-plan", "launchedBy": {"id": "previous", "kind": "user"}}
        row(root, control)
        row("bridge", {"flowName": "Bridge"}, time=9)
        approval_token = token("Approve-雪", "approval", "WaitFor/Review-雪#2")
        row("approval", {"flowName": "Approve-雪"}, status="suspended", time=11,
            reason="approval", wait=approval_token, request='{"question":"continue?"}')
        row("detached", {"flowName": "Detached", "onParentExit": "detach"}, status="suspended", time=6,
            reason="approval", wait="opaque-detached")
        row("terminal", {"flowName": "Terminal"}, status="completed", finished=12)
        row("follow-up", {"flowName": "Follow", "onParentExit": "detach"}, status="suspended", time=13,
            parent=root, lineage=root, index=1, reason="event", wait=token("Follow", "follow-up", "WaitFor/resume"))
        row("opaque-event", {"flowName": "Other"}, status="suspended", time=13, reason="event", wait="no-token")
        row("unnamed-approval", {"flowName": "Other"}, status="suspended", time=15, reason="approval", wait="opaque")
        row("corrupt-control", {"runId": "corrupt-control", "flowName": "NotControl"})
        row("unrelated", {"flowName": "Unrelated"}, status="suspended", reason="approval", wait="foreign")

        writer.executemany("INSERT INTO flows_run_parents VALUES (?, ?, ?)", [
            (1, root, "bridge"), (2, "bridge", "approval"), (3, root, "approval"), (4, root, "detached"),
            (5, root, "opaque-event"), (6, "bridge", "unnamed-approval"), (7, "approval", root),
            (8, "terminal", "approval"),
        ])
        writer.execute("INSERT INTO control_runs VALUES (?, 1, 'launch-principal', 'user')", (root,))
        writer.execute("INSERT INTO control_run_resumes VALUES (?, 19, 12)", (root,))
        writer.execute("""INSERT INTO flows_journal_events
            VALUES ('follow-up', 0, 'fork-marker', 'fixture', 0, 0, 'flows.time-travel.fork-created', '{}', '{}')""")
    summary = command(db, root)
    assert summary["runId"] == root and summary["flowId"] == "Parent"
    assert summary["createdAt"] == 7 and summary["updatedAt"] == 9 and summary["planDigest"] == "accepted-plan"
    assert summary["status"] == "waiting-approval"
    assert summary["launchedBy"] == {"id": "launch-principal", "kind": "user"} and summary["pendingResume"] == 19
    assert [wait["runId"] for wait in summary["pendingWaits"]] == ["approval", "follow-up", "unnamed-approval"]
    assert summary["pendingWaits"][0] == {"runId": "approval", "flowId": "Approve-雪", "name": "Review-雪",
        "attempt": 2, "token": approval_token, "tokenDigest": hashlib.sha256(approval_token.encode()).hexdigest(),
        "reason": "approval", "createdAt": 11, "request": {"question": "continue?"}}
    assert summary["pendingWaits"][1]["name"] == "resume" and "attempt" not in summary["pendingWaits"][1]
    assert "name" not in summary["pendingWaits"][2]

    approval = command(db, "approval")
    assert approval["parentRunId"] == "bridge" and approval["origin"] == "child" and approval["waitingReason"] == "approval"
    child = command(db, "follow-up")
    assert child["parentRunId"] == root and child["lineageId"] == root and child["roundOrdinal"] == 1
    assert child["origin"] == "fork" and child["status"] == "parked"
    terminal = command(db, "terminal")
    assert terminal["status"] == "completed" and terminal["updatedAt"] == 12 and terminal["pendingWaits"]
    command(db, "corrupt-control", error="decode_failed")
    command(db, "missing", error="run_not_found")

    def status(run):
        response = subprocess.run([binary, "control", "run-status", run, "--state", db, "--json", "--now", "25"],
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    attention = status(root)
    assert attention["state"] == "waiting-approval" and attention["attention"] == "awaiting-approval"
    assert attention["freshness"] == "unobserved"

    # Replace the authoritative state and its matching journal observation in a
    # single transaction while Control reads both. A mixed snapshot would be
    # unobserved because the old incarnation's event was removed.
    isolate = "isolation"

    def publish(writer, version, fresh=False):
        state = {"runId": isolate, "flowId": "Snapshot", "status": "accepted", "createdAt": 1,
                 "updatedAt": version, "ownerId": f"owner-{version}"}
        fact = {"subjectId": f"run:{isolate}", "state": state["status"], "checkerId": "fixture",
                "monitorId": "writer", "evidenceSeq": 0, "observedAt": 20, "expiresAt": 30, "durationMs": 0,
                "outcome": "ok", "report": {"activity": "working", "reason": "ok"}}
        framed = [state.get(key) for key in ("runId", "createdAt", "updatedAt", "ownerId", "parkedBy", "status", "waitingReason")]
        fact["incarnation"] = hashlib.sha256(json.dumps(framed, separators=(",", ":")).encode()).hexdigest()
        if fresh:
            writer.execute("INSERT INTO flows_runs (run_id, state_json, status, created_at_ms) VALUES (?, ?, 'pending', 1)",
                           (isolate, json.dumps(state)))
        else:
            writer.execute("UPDATE flows_runs SET state_json = ? WHERE run_id = ?", (json.dumps(state), isolate))
        writer.execute("DELETE FROM flows_journal_events WHERE run_id = ?", (isolate,))
        writer.execute("""INSERT INTO flows_journal_events
            VALUES (?, ?, ?, 'fixture', ?, 0, 'control.status.observed', ?, '{}')""",
                       (isolate, version, f"isolation:{version}", version, json.dumps(fact)))

    with sqlite3.connect(db) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        publish(writer, 1, fresh=True)
    stop = threading.Event()
    writes = []

    def churn():
        with sqlite3.connect(db) as writer:
            version = 2
            while not stop.is_set():
                publish(writer, version)
                writer.commit()
                writes.append(version)
                version += 1
                time.sleep(0.002)

    writer_thread = threading.Thread(target=churn)
    writer_thread.start()
    try:
        for _ in range(24):
            projection = status(isolate)
            assert projection["freshness"] == "fresh" and projection["activity"] == "working"
            assert projection["health"] == "healthy" and projection["reason"] == "ok"
            assert projection["updatedAt"] == max(20, projection["provenance"]["version"])
    finally:
        stop.set()
        writer_thread.join(5)
    assert len(writes) > 2 and not writer_thread.is_alive()

    old = Path(scratch).resolve() / "old.sqlite"
    with sqlite3.connect(old) as writer:
        writer.executescript((fixtures / "run_store_v1001.sql").read_text())
        writer.execute("INSERT INTO flows_runs (run_id, state_json, status, created_at_ms) VALUES (?, ?, 'pending', 3)",
                       ("legacy", '{"flowName":"Legacy"}'))
    assert command(old, "legacy") == {"runId": "legacy", "flowId": "Legacy", "status": "accepted", "createdAt": 3, "updatedAt": 3}

print("Control summaries passed both state formats, attached waits, cycles, fork precedence, legacy schema, and concurrent status snapshots.")
