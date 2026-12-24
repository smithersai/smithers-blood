"""Verify inclusive state reconstruction and immutable inherited origins."""

import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 79973
decision = "flows.engine.run-decision"


def call(args, payload=None, *, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(payload).encode() if payload is not None else None,
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def event(sql, run, seq, kind, lineage, payload):
    sql.execute("""INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'source',?,0,?,?,?)""",
                (run, seq, f"{run}:{seq}", seq, kind, json.dumps(payload),
                 json.dumps({"lineageId": lineage} if lineage is not None else {})))


def fork(sql, name, current, kind="fork"):
    sql.execute("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'pending',0,?)",
                (name, json.dumps(current)))
    sql.execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
        VALUES ('ancestor',8,?,?,1)""", (name, kind))


with tempfile.TemporaryDirectory(prefix="blood-state-history-") as directory:
    path = Path(directory) / "state.sqlite"
    call(["database", "migrate", "--state", path, "--json", "--time-travel"])

    def state_at(run, lineage, seq, **options):
        return call(["time-travel", "state-at", "--state", path, "--json"],
                    {"runId": run, "frame": {"lineageId": lineage, "seq": seq}}, **options)

    rng = random.Random(seed)
    events = []
    original = {"version": 1, "flowName": "snow-雪", "payload": {"before": True}, "unknown": 8,
                "parentExecutionId": "old-parent", "forkKeyRunIds": ["old"],
                "retryFrom": {"source": "prior", "boundaries": [], "extra": None},
                "failureSites": [None, {"executionId": "site", "attempts": 2, "hidden": True}]}
    current = {"version": 1, "flowName": "now", "payload": {"data": [3, None]}, "forkKeyRunIds": ["origin"],
               "parentExecutionId": "new-parent"}
    with sqlite3.connect(path) as sql:
        for seq in range(1, 91):
            kind = rng.choice([decision, decision, "unrelated-event"])
            lineage = rng.choice(["a", "b", None])
            body = rng.choice([{}, {"state": None}, {"state": {"index": seq}}, {"state": [seq]}])
            event(sql, "ordinary", seq, kind, lineage, body)
            events.append((seq, kind, lineage, body))
        event(sql, "nullable", 4, decision, None, {"state": None})
        event(sql, "nullable", 5, decision, None, {"decision": "claimed"})
        for run in ("modern", "legacy", "child", "bad-envelope", "bad-prefix", "bad-ignored"):
            row = current.copy()
            if run == "legacy":
                row.pop("forkKeyRunIds")
            if run == "child":
                row.pop("parentExecutionId")
            if run in ("bad-envelope", "bad-ignored"):
                row["maxRounds"] = 9007199254740992
            fork(sql, run, row, "child" if run == "child" else "fork")
            if run != "bad-ignored":
                event(sql, run, 8, decision, "ancestor", {"state": None if run == "bad-prefix" else original})
                event(sql, run, 9, decision, "other", {})
        oversized = "deep"
        for _ in range(260):
            oversized = [oversized]
        event(sql, "ordinary", 100, decision, "a", {"state": oversized})

    assert state_at("nullable", "a", 3) == {}
    assert state_at("nullable", "a", 4) == {"state": None}
    assert state_at("nullable", "a", 5) == {"state": None}
    for _ in range(72):
        frame = rng.randrange(96)
        lineage = rng.choice(["a", "b", "missing"])
        candidates = [body for seq, kind, owner, body in events
                      if seq <= frame and kind == decision and owner in (None, lineage) and "state" in body]
        assert state_at("ordinary", lineage, frame) == (candidates[-1] if candidates else {})
    assert state_at("ordinary", "b", 100) == state_at("ordinary", "b", 99)
    assert state_at("ordinary", "a", 100, error="decode_failed") is None
    assert state_at("unknown", "a", 8) == {}
    assert state_at("modern", "fork-lineage", 7) == {}
    projected = {**original, "payload": current["payload"], "forkKeyRunIds": current["forkKeyRunIds"],
                 "parentExecutionId": current["parentExecutionId"]}
    projected.pop("unknown")
    projected["retryFrom"] = {"source": "prior", "boundaries": []}
    projected["failureSites"] = [None, {"executionId": "site", "attempts": 2}]
    assert state_at("modern", "fork-lineage", 8) == {"state": projected}
    assert state_at("modern", "fork-lineage", 9) == {"state": projected}
    assert state_at("child", "fork-lineage", 9) == {"state": {**projected, "parentExecutionId": "old-parent"}}
    assert state_at("legacy", "fork-lineage", 9) == {"state": original}
    assert state_at("bad-envelope", "fork-lineage", 9, error="decode_failed") is None
    assert state_at("bad-prefix", "fork-lineage", 9, error="decode_failed") is None
    assert state_at("bad-ignored", "fork-lineage", 9) == {}

print(f"State history matched 72 independent prefix queries, explicit nulls, and fork and child origins with seed {seed}.")
