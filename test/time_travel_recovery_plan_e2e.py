"""Compare native recovery classifications with an independent evidence oracle."""

import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 80203


def invoke(args, body=None, *, error=None):
    result = subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def specification(phase, count, tail, generation, archived, live, terminal, floor):
    available = None if floor is not None and floor > 6 else live
    if phase in ("archive_committed", "completed"):
        committed = True
    elif count == 0:
        committed = False
    elif tail is not None and generation is not None:
        committed = (tail, generation) in archived
    elif available is None:
        committed = None
    elif available or tail is None:
        committed = False
    else:
        committed = any(seq == tail for seq, _ in archived)
    if committed is None or (committed and not terminal and available is None):
        disposition = "history_unavailable"
    elif not committed:
        disposition = "roll_back"
    elif available and not terminal:
        disposition = "advanced"
    else:
        disposition = "complete"
    return disposition, committed, available


def make_detail(phase, count, tail, generation):
    detail = {"version": 1, "phase": phase, "originalStatus": "suspended", "suffixCount": count,
              "warnings": [], "cancelledChildren": []}
    if generation is not None:
        detail["generation"] = generation
    if tail is not None:
        detail["suffixTailSeq"] = tail
    return detail


with tempfile.TemporaryDirectory(prefix="blood-recovery-plan-") as directory:
    path = Path(directory) / "engine.sqlite"
    invoke(["database", "migrate", "--state", path, "--json", "--time-travel"])
    rng = random.Random(seed)
    expected = []

    def admit(sql, suffix, *, phase="compensated", count=1, tail=8, generation=0, archived=(),
              live=False, terminal=False, floor=None, children=False, invalid=None, missing=False):
        run = f"run:{suffix}"
        audit = f"audit:{suffix}"
        status = "completed" if terminal else "suspended"
        detail = make_detail(phase, count, tail, generation)
        if children:
            detail["pendingChildren"] = ["child:1", "child:2"]
            detail["compensation"] = {"handlerReceipts": []}
        if invalid is not None:
            detail["generation"] = invalid
        if not missing:
            sql.execute("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,?,0,'{}')", (run, status))
        sql.execute("""INSERT INTO flows_time_travel_audits (id,run_id,lineage_id,seq,status,detail_json)
          VALUES (?,?,'lineage',5,'in_progress',?)""", (audit, run, json.dumps(detail)))
        if live:
            sql.execute("""INSERT INTO flows_journal_events
              (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
              VALUES (?,7,?,'recovery',0,0,'example','null','{}')""", (run, f"{run}:live"))
        if floor is not None:
            sql.execute("""INSERT INTO flows_journal_checkpoints (run_id,seq,state_json,created_at_ms,compacted_at_ms)
              VALUES (?,?,'null',0,1)""", (run, floor))
        sql.executemany("""INSERT INTO flows_time_travel_archive
          (run_id,generation,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json,archived_at_ms)
          VALUES (?,?,?,?,'recovery',0,0,'example','null','{}',7)""",
                        [(run, gen, seq, f"{run}:{gen}:{seq}") for seq, gen in archived])
        common = {"auditId": audit, "runId": run, "pendingChildren": 2 if children else 0, "hasCompensation": children}
        if invalid is not None:
            expected.append({**common, "route": "invalid_detail"})
        elif missing:
            expected.append({**common, "route": "missing_run", "phase": phase})
        else:
            route, committed, available = specification(phase, count, tail, generation, archived, live, terminal, floor)
            answer = {**common, "route": route, "phase": phase}
            if committed is not None:
                answer["archiveCommitted"] = committed
            if available is not None:
                answer["liveSuffix"] = available
            expected.append(answer)

    with sqlite3.connect(path) as sql:
        admit(sql, "confirmed-and-advanced", archived=[(8, 0)], live=True, children=True)
        admit(sql, "terminal-and-advanced", archived=[(8, 0)], live=True, terminal=True)
        admit(sql, "terminal-uncommitted", archived=[(8, 2)], live=True, terminal=True)
        admit(sql, "terminal-external", archived=[(8, 0)], terminal=True, children=True)
        admit(sql, "terminal-receipt", archived=[(8, 2)], terminal=True)
        admit(sql, "terminal-invalid", terminal=True, invalid=False)
        admit(sql, "wrong-generation", archived=[(8, 1)])
        admit(sql, "legacy-tail-empty", generation=None, archived=[(8, 0)])
        admit(sql, "legacy-live-tail", generation=None, archived=[(8, 0)], live=True)
        admit(sql, "incomplete-history", generation=None, archived=[(8, 0)], floor=7)
        admit(sql, "empty-known-cut", phase="archive_committed", count=0)
        admit(sql, "invalid-detail", invalid=9007199254740992)
        admit(sql, "missing-run", missing=True)
        for index in range(96):
            count = rng.choice([0, 1, 4])
            phase = rng.choice(["audit_written", "compensated", "archive_committed", "completed"])
            terminal = rng.choice([True, False])
            live = rng.choice([True, False])
            floor = rng.choice([None, None, 6, 8])
            archived = rng.choice([[], [(8, 0)], [(8, 1)], [(8, 2), (9, 0)]])
            generation = rng.choice([None, 0, 1])
            tail = rng.choice([None, 8, 9])
            admit(sql, f"generated-{index}", phase=phase, count=count, terminal=terminal, live=live, floor=floor,
                  archived=archived, generation=generation, tail=tail)

    assert invoke(["time-travel", "recovery-plan", "--state", path, "--json"]) == expected
    with sqlite3.connect(path) as sql:
        before = sql.execute("SELECT * FROM flows_runs ORDER BY run_id").fetchall()
        sql.execute("""INSERT INTO flows_time_travel_receipts (id,audit_id,effect_id,receipt_json)
          VALUES ('receipt','audit:terminal-receipt','action','null')""")
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_audits WHERE status='in_progress'").fetchone() == (len(expected),)

    def resolve(name, **options):
        return invoke(["time-travel", "recover-terminal", "--state", path, "--json"],
                      {"id": f"audit:{name}"}, **options)

    assert resolve("terminal-and-advanced") == {"auditId": "audit:terminal-and-advanced", "outcome": "completed"}
    assert resolve("terminal-and-advanced")["outcome"] == "already_resolved"
    assert resolve("terminal-uncommitted")["outcome"] == "rolled_back"
    assert resolve("terminal-external")["outcome"] == "needs_external_recovery"
    assert resolve("terminal-receipt")["outcome"] == "needs_external_recovery"
    resolve("terminal-invalid", error="decode_failed")
    resolve("confirmed-and-advanced", error="busy")
    resolve("absent-audit", error="not_found")
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT * FROM flows_runs ORDER BY run_id").fetchall() == before
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_audits WHERE status='in_progress'").fetchone() == (len(expected) - 2,)
        assert sql.execute("SELECT status FROM flows_time_travel_audits WHERE id='audit:terminal-uncommitted'").fetchone() == ("failed",)

print(f"Verified {len(expected)} recovery plans and fenced terminal settlement with seed {seed}.")
