"""Check the rewind audit fence through native storage and run admission commands."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 80111
initial = ("deferred", 52, "existing-token", '{ "value": [1,null] }')
owner = {"hostId": "local", "pid": 19, "nonce": "worker"}
pending = {"status": "pending", "owner": None, "heartbeatAtMs": None}


def invoke(args, body=None):
    return subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                          capture_output=True, timeout=20)


def accepted(result):
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def rejected(result, label):
    assert result.returncode == 1 and not result.stdout and result.stderr == label.encode() + b"\n", result


def wait(sql, run):
    return sql.execute("SELECT waiting_reason,waiting_wake_at_ms,waiting_token,waiting_request FROM flows_runs WHERE run_id=?",
                       (run,)).fetchone()


def insert(sql, run, waiting=(None, None, None, None)):
    sql.execute("""INSERT INTO flows_runs
      (run_id,status,created_at_ms,state_json,waiting_reason,waiting_wake_at_ms,waiting_token,waiting_request)
      VALUES (?,'pending',0,'{}',?,?,?,?)""", (run, *waiting))


def record(run, audit, **kwargs):
    return {"id": audit, "runId": run, "frame": {"lineageId": "lineage", "seq": 9},
            "status": "in_progress", **kwargs}


with tempfile.TemporaryDirectory(prefix="blood-rewind-audits-") as directory:
    state = Path(directory) / "engine.sqlite"
    accepted(invoke(["database", "migrate", "--state", state, "--json", "--time-travel"]))

    def travel(verb, body=None):
        return invoke(["time-travel", verb, "--state", state, "--json"], body)

    def advance(audit, **patch):
        return travel("update-audit", {"id": audit, "patch": patch})

    def claim(run, verb="claim", **data):
        request = {"expected": pending, **data}
        return accepted(invoke(["runs", verb, run, "--state", state, "--json"], request))

    with sqlite3.connect(state) as sql:
        for run in ["concurrent", "complete", "busy", "activation", "rollback", "foreign", "bad-saved"]:
            insert(sql, run, initial)
    assert accepted(travel("pending-audits")) == []
    with ThreadPoolExecutor(max_workers=8) as workers:
        requested = [record("concurrent", f"audit:{i}") for i in range(8)]
        results = list(workers.map(lambda body: travel("write-audit", body), requested))
    winners = [request for request, result in zip(requested, results, strict=True)
               if result.returncode == 0 and accepted(result)]
    assert len(winners) == 1
    for result in results:
        if result.returncode:
            rejected(result, "busy")
    winner = winners[0]["id"]
    assert accepted(travel("pending-audits")) == winners
    with sqlite3.connect(state) as sql:
        held = wait(sql, "concurrent")
        assert held[:3] == ("quarantine", None, f"time-travel:{winner}")
        assert tuple(json.loads(held[3]).values()) == initial

    assert claim("concurrent", claimant=owner, nowMs=51) == {"_tag": "SnapshotChanged"}
    assert claim("concurrent", "claim-and-own", owner=owner, nowMs=51) == {"_tag": "SnapshotChanged"}
    rejected(advance(winner, runId="spoof"), "invalid")
    rejected(advance(winner, status=None), "invalid")
    rejected(advance(winner, status="unknown"), "invalid")
    rejected(advance("unknown", status="failed"), "not_found")
    assert accepted(advance(winner, detail=None, rateLimit={"budget": 4})) is True
    assert accepted(travel("pending-audits")) == [{**winners[0], "detail": None, "rateLimit": {"budget": 4}}]
    assert accepted(advance(winner, status="failed")) is True
    rejected(advance(winner, status="in_progress"), "invalid")
    with sqlite3.connect(state) as sql:
        assert wait(sql, "concurrent") == initial
    assert claim("concurrent", "claim-and-own", owner=owner, nowMs=51) == {"_tag": "Activated"}

    assert accepted(travel("write-audit", record("complete", "finished", detail={"phase": "ready"}))) is True
    receipt = {"id": "receipt", "auditId": "finished", "effectId": "original-effect", "receipt": {"opaque": [1, None]}}
    assert accepted(travel("record-receipt", receipt)) is True
    rejected(travel("record-receipt", receipt), "persistence_failed")
    assert accepted(advance("finished", status="completed")) is True
    with sqlite3.connect(state) as sql:
        assert wait(sql, "complete") == (None, None, None, None)
        assert sql.execute("SELECT receipt_json FROM flows_time_travel_receipts WHERE id='receipt'").fetchone() == ('{"opaque":[1,null]}',)

    assert claim("busy", claimant=owner, nowMs=51) == {"_tag": "Claimed", "claimedAtMs": 51}
    rejected(travel("write-audit", record("busy", "busy-audit")), "busy")
    assert claim("activation", claimant=owner, nowMs=51) == {"_tag": "Claimed", "claimedAtMs": 51}
    with sqlite3.connect(state) as sql:
        # A pinned JS coordinator can claim a run before publishing its fence.
        sql.execute("""UPDATE flows_runs SET waiting_reason='quarantine',waiting_token='time-travel:external'
          WHERE run_id='activation'""")
        sql.execute("""CREATE TRIGGER fail_audit_wait BEFORE UPDATE OF waiting_reason ON flows_runs
          WHEN NEW.run_id='rollback' BEGIN SELECT RAISE(ABORT,'injected audit hold failure'); END""")
    assert claim("activation", "activate", claimant=owner, claimedAtMs=51) == {"_tag": "SnapshotChanged"}
    rejected(travel("write-audit", record("rollback", "rollback-audit")), "persistence_failed")
    with sqlite3.connect(state) as sql:
        assert sql.execute("SELECT id FROM flows_time_travel_audits WHERE id IN ('rollback-audit','busy-audit')").fetchall() == []
        assert wait(sql, "rollback") == initial
        assert sql.execute("SELECT claim_host_id FROM flows_runs WHERE run_id='activation'").fetchone() == (None,)

    assert accepted(travel("write-audit", record("foreign", "foreign-audit"))) is True
    assert accepted(travel("write-audit", record("bad-saved", "bad-saved-audit"))) is True
    with sqlite3.connect(state) as sql:
        sql.execute("""UPDATE flows_runs SET waiting_token='time-travel:somebody-else' WHERE run_id='foreign'""")
        sql.execute("""UPDATE flows_runs SET waiting_request='{}' WHERE run_id='bad-saved'""")
        displaced = wait(sql, "foreign")
    assert accepted(advance("foreign-audit", status="failed")) is True
    rejected(advance("bad-saved-audit", status="failed"), "decode_failed")
    with sqlite3.connect(state) as sql:
        assert wait(sql, "foreign") == displaced
        assert sql.execute("SELECT status FROM flows_time_travel_audits WHERE id='bad-saved-audit'").fetchone() == ("in_progress",)

    rng = random.Random(seed)
    with sqlite3.connect(state) as sql:
        matrix = {}
        for i in range(24):
            run = f"generated:{i}"
            original = rng.choice([initial, (None, None, None, None), ("timer", 0, "timer", '{"one":1}')])
            disposition = rng.choice(["failed", "completed"])
            insert(sql, run, original)
            matrix[run] = (original, disposition)
    for run, (original, disposition) in matrix.items():
        assert accepted(travel("write-audit", record(run, run))) is True
        assert accepted(advance(run, status=disposition)) is True
        with sqlite3.connect(state) as sql:
            assert wait(sql, run) == (original if disposition == "failed" else (None, None, None, None))

print(f"Verified rewind quarantine, exact restoration, rollback, concurrent admission and post-claim fencing with seed {seed}.")
