"""Drive the native observational Control health projection."""

import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys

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

print("Control health passed lifecycle precedence, freshness cutoffs, incarnation digests, and 48 generated evidence orderings.")
