"""Drive the native observational Control health projection."""

import hashlib
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
base = {"subjectId": "session:snow-雪", "state": "running", "incarnation": "owner:one",
        "baseHealth": "healthy", "now": 25, "updatedAt": 10}
template = {"subjectId": base["subjectId"], "state": "running", "checkerId": "fixture",
            "monitorId": "test", "incarnation": base["incarnation"], "evidenceSeq": 3,
            "observedAt": 20, "expiresAt": 30, "durationMs": 1, "outcome": "ok",
            "report": {"activity": "working"}}


def reading(sequence=9, **overrides):
    return {"observation": {**template, **overrides}, "sequence": sequence}


def command(patch=None, error=None):
    response = subprocess.run([binary, "control", "health", "--json"],
                              input=json.dumps({**base, **(patch or {})}).encode(), capture_output=True, timeout=15)
    if error:
        assert response.returncode == 1 and response.stdout == b"", response
        assert json.loads(response.stderr) == {"error": error}
        return None
    assert response.returncode == 0 and response.stderr == b"", response
    return json.loads(response.stdout)


assert command() == {"subjectId": base["subjectId"], "state": "running", "activity": "unknown",
                     "health": "unknown", "attention": "none", "freshness": "unobserved", "updatedAt": 10}
active = command({"latest": reading()})
assert active["activity"] == "working" and active["freshness"] == "fresh" and active["health"] == "healthy"
assert active["provenance"] == {"checkerId": "fixture", "monitorId": "test", "observedAt": 20, "expiresAt": 30,
                                "evidenceSeq": 3, "incarnation": base["incarnation"], "version": 9}
assert active["updatedAt"] == 20
for change in ({"now": 19}, {"now": 30}, {"incarnation": "new-owner"}, {"state": "spawning"}, {"evidenceSeq": 4}):
    stale = command({"latest": reading(), **change})
    assert stale["freshness"] == "stale" and stale["activity"] == stale["health"] == "unknown", stale
for status in ("timeout", "error", "interrupted", "discarded"):
    stale = command({"latest": reading(outcome=status, reason="probe-error")})
    assert stale["reason"] == "probe-error" and stale["freshness"] == "stale" and stale["activity"] == "unknown"

for state, waiting, health, attention, reason in (
    ("parked", "approval", "awaiting-human", "awaiting-approval", "awaiting-reply"),
    ("waiting-approval", None, "awaiting-human", "awaiting-approval", "awaiting-reply"),
    ("parked", "released", "awaiting-human", "needs-resume", "released"),
    ("parked", "timer", "healthy", "none", "timer-wait"),
    ("parked", "quota", "healthy", "none", "quota-wait"),
    ("parked", "event", "healthy", "none", "event-wait"),
):
    status = command({"state": state, "waitingReason": waiting, "latest": reading(state=state)})
    assert (status["health"], status["attention"], status["reason"], status["activity"]) == (health, attention, reason, "unknown")
for state, code, health in (("completed", None, "healthy"), ("failed", None, "failing"), ("cancelled", None, "healthy"),
                            ("exited", None, "unknown"), ("exited", 0, "healthy"), ("exited", 3, "failing")):
    status = command({"state": state, "exitCode": code, "latest": reading(state=state)})
    assert status["health"] == health and status["activity"] == "unknown"

for reason, base_health, activity, expected in (
    ("no-progress", "healthy", "idle", ("stalled", "unhealthy")),
    ("no-progress", "failing", "working", ("failing", "unhealthy")),
    ("unreachable", "healthy", "unknown", ("failing", "unhealthy")),
    ("prompt-detected", "healthy", "needs-input", ("healthy", "needs-input")),
    ("ok", None, "working", ("unknown", "none")),
):
    status = command({"baseHealth": base_health, "latest": reading(report={"activity": activity, "reason": reason})})
    assert (status["health"], status["attention"]) == expected

rng = random.Random(74509)
for _ in range(48):
    records = [reading(sequence, evidenceSeq=rng.randrange(10), observedAt=rng.randrange(1, 29),
                       outcome=rng.choice(("ok", "ok", "discarded")),
                       incarnation=rng.choice((base["incarnation"], base["incarnation"], "other-owner")))
               for sequence in range(rng.randrange(30))]
    eligible = [row for row in records if row["observation"]["incarnation"] == base["incarnation"]
                and row["observation"]["outcome"] != "discarded"]
    expected = max(eligible, key=lambda value: (value["observation"]["evidenceSeq"], value["sequence"]), default=None)
    rng.shuffle(records)
    result = command({"observations": records})
    assert result == command({"latest": expected})

command({"latest": reading(report={"activity": "arbitrary"})}, error="invalid_health_input")
command({"latest": reading(reason="private-terminal-text")}, error="invalid_health_input")
command({"latest": reading(), "observations": []}, error="invalid_health_input")
command({"observations": [reading()] * 2049}, error="health_evidence_limit")

for fields in (
    {"runId": "run-雪🚀", "status": "accepted", "createdAt": 0, "updatedAt": 1},
    {"runId": "run-雪🚀", "status": "parked", "createdAt": 0, "updatedAt": 9007199254740991,
     "ownerId": None, "parkedBy": "parked-owner", "waitingReason": "approval"},
    {"runId": 'run-\"\\雪', "status": "running", "createdAt": 3, "updatedAt": 6,
     "ownerId": "current", "waitingReason": None},
):
    parts = [fields.get(key) for key in ("runId", "createdAt", "updatedAt", "ownerId", "parkedBy", "status", "waitingReason")]
    expected = hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    result = subprocess.run([binary, "control", "incarnation", "--json"], input=json.dumps(fields).encode(),
                            capture_output=True, timeout=15)
    assert result.returncode == 0 and not result.stderr, result
    assert json.loads(result.stdout) == {"incarnation": expected}


with tempfile.TemporaryDirectory(prefix="blood-control-status-") as scratch:
    db = Path(scratch).resolve() / "engine.sqlite"
    run = {"runId": "projected-雪", "createdAt": 0, "updatedAt": 10, "ownerId": "incumbent", "status": "running"}
    run_id = run["runId"]
    wire_identity = [run.get(key) for key in ("runId", "createdAt", "updatedAt", "ownerId", "parkedBy", "status", "waitingReason")]
    identity = hashlib.sha256(json.dumps(wire_identity, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    observed = {**template, "subjectId": "run:" + run_id, "incarnation": identity, "evidenceSeq": 2}

    def insert(writer, seq, kind, payload, active=run_id):
        writer.execute("INSERT INTO flows_journal_events VALUES (?, ?, ?, 'fixture', ?, 0, ?, ?, '{}')",
                       (active, seq, f"status:{active}:{seq}", seq, kind, json.dumps(payload)))

    def run_status(patch=None, *args, error=None):
        result = subprocess.run([binary, "control", "run-status", "--state", db, "--json", "--now", "25", *args],
                                input=json.dumps({**run, **(patch or {})}).encode(), capture_output=True, timeout=20)
        if error:
            assert result.returncode == 1 and not result.stdout, result
            assert json.loads(result.stderr) == error, result
            return None
        assert result.returncode == 0 and not result.stderr, result
        return json.loads(result.stdout)

    with sqlite3.connect(db) as writer:
        writer.execute("CREATE TABLE flows_migrations (migration_id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        writer.executescript((Path(__file__).with_name("fixtures") / "journal_writer.sql").read_text())
        insert(writer, 2, "flows.engine.attempt-started", {})
        insert(writer, 20, "control.status.observed", observed)
        insert(writer, 40, "control.status.observed", {**observed, "incarnation": "old-process", "evidenceSeq": 900})
        insert(writer, 45, "control.status.observed", {**observed, "outcome": "arbitrary"})
        insert(writer, 47, "control.monitor.beat", None)
        insert(writer, 98, "flows/notifications/Admitted", {})
        insert(writer, 99, "flows.alerts.health", {})
        insert(writer, 999, "execution-foreign", {}, "foreign-run")
    result = run_status()
    assert result["provenance"]["version"] == 20
    assert (result["health"], result["activity"], result["freshness"]) == ("healthy", "working", "fresh")

    with sqlite3.connect(db) as writer:
        insert(writer, 101, "flows.engine.attempt-finished", {"state": "failed"})
    result = run_status()
    assert result["freshness"] == "stale" and result["health"] == "unknown"
    assert result["provenance"]["version"] == 20
    with sqlite3.connect(db) as writer:
        insert(writer, 103, "control.status.observed", {**observed, "evidenceSeq": 101})
    result = run_status()
    assert result["health"] == "failing" and result["provenance"]["version"] == 103
    assert run_status({"roundOrdinal": 32})["health"] == "runaway-loop"
    parked = run_status({"status": "parked", "waitingReason": "approval"})
    assert parked["attention"] == "awaiting-approval" and parked["freshness"] == "unobserved"
    with sqlite3.connect(db) as writer:
        writer.execute("INSERT INTO flows_journal_checkpoints VALUES (?, 47, '{}', 5, 6)", (run_id,))
    run_status(error={"error": "compacted", "checkpointSeq": 47})
    assert run_status(None, "--after", "46") == result

print("Control health passed lifecycle precedence, freshness cutoffs, incarnation digests, persisted journal status, and 48 generated evidence orderings.")
