"""Exercise the read-only compensation preflight against the pinned SQLite tables."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
run = "effect-preflight"
event_type = "flows.time-travel.effect-boundary"


def assess(path, *args, error=None):
    result = subprocess.run(
        [binary, "journal", "assess-effects", run, "--state", path, "--json", *args],
        capture_output=True, timeout=20,
    )
    if error:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr)["error"] == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="smithers-effect-assessment-") as scratch:
    path = Path(scratch).resolve() / "engine.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE flows_migrations (migration_id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        for fixture in ("journal_writer.sql", "step_cache.sql"):
            db.executescript((fixtures / fixture).read_text())
        db.execute("INSERT INTO flows_step_cache VALUES ('in-cache', 'null', '{}', 0, 'older-run', 0)")
        entries = [
            (5, "sealed-hit", "sealed", {"cacheKey": "in-cache"}),
            (11, "sealed-missing-key", "sealed", {}),
            (19, "sealed-miss", "sealed", {"cacheKey": "absent", "residue": "Recorded residue"}),
            (23, "workspace", "compensable", {"changeId": "old-pre-image"}),
            (27, "external", "irreversible", {}),
        ]
        for seq, identity, tier, fields in reversed(entries):
            effect = {"id": identity, "kind": identity, "tier": tier, "status": "succeeded",
                      "runId": run, "lineageId": run, "durableBoundary": True, "providerStream": False, **fields}
            db.execute("INSERT INTO flows_journal_events VALUES (?, ?, ?, 'fixture', ?, 0, ?, ?, '{}')",
                       (run, seq, f"event-{seq}", seq, event_type, json.dumps({"version": 1, "effect": effect})))
    original = path.read_bytes()
    plan = assess(path)
    assert [effect["seq"] for effect in plan["effects"]] == [entry[0] for entry in entries]
    classifications = ["warning", "blocking", "blocking", "blocking", "blocking"]
    assert [verdict["classification"] for verdict in plan["assessments"]] == classifications
    assert [verdict["effect"] for verdict in plan["assessments"]] == plan["effects"]
    assert plan["assessments"][2]["residue"] == "Recorded residue"
    assert plan["assessments"][4]["reason"] == "No compensation handler is registered for external."
    assert plan["assessments"][3]["reason"] == "The target frame has no recorded jj snapshot pointer."

    workspace = assess(path, "--snapshot", "--after", "19", "--target-change", "target-change")
    assert [verdict["classification"] for verdict in workspace["assessments"]] == ["revertible", "blocking"]
    assert workspace["targetChangeId"] == "target-change" and "targetOperationId" not in workspace
    unavailable = assess(path, "--whole-repo", "--target-change", "target-change")
    assert unavailable["assessments"][3]["reason"] == "The target frame has no recorded jj operation."
    repo = assess(path, "--whole-repo", "--target-operation", "operation", "--target-change", "target-change")
    assert repo["targetOperationId"] == "operation"
    assert repo["assessments"][3]["reason"] == "The repository will be restored to jj operation operation."
    assess(path, "--target-change", "", error="invalid_rewind_target")
    assert original == path.read_bytes()

    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE flows_step_cache")
    assess(path, error="effect_cache_lookup_failed")
    assert assess(path, "--after", "19")["assessments"][0]["classification"] == "blocking"

print("Effect preflight passed pinned journal/cache, workspace targets, suffix ordering, and read-only failure checks.")
