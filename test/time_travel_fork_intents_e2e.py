"""Exercise fork reservation and cleanup fencing through SQLite with separate processes."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
safe = 9007199254740991


def call(args, data=None, *, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(data).encode() if data is not None else None,
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-fork-intents-") as directory:
    db = Path(directory) / "state.sqlite"
    call(["database", "migrate", "--state", db, "--json", "--time-travel"])

    def fork(verb, data, **options):
        return call(["time-travel", verb, "--state", db, "--json"], data, **options)

    def reserve(frame="lineage"):
        return fork("reserve-fork", {"runId": "root:雪", "frame": {"lineageId": frame, "seq": 42}})

    def abandon(cutoff, **options):
        return fork("abandon-forks", {"staleBeforeMs": cutoff}, **options)

    def forget(child, stamp):
        return fork("forget-fork", {"childRunId": child, "reclaimedAtMs": stamp})

    def renew(child, **options):
        return fork("renew-fork", {"childRunId": child}, **options)

    with sqlite3.connect(db) as sql:
        sql.execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
            VALUES ('root:雪',42,'root:雪:fork:42:1','fork',0)""")
        sql.execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
            VALUES ('root:雪',42,'ordinary-child','child',1)""")
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(reserve, ["lineage", "same-coordinate"] * 8))
    assert set(ids) == {f"root:雪:fork:42:{n}" for n in range(2, 18)}
    first = "root:雪:fork:42:2"
    assert renew("absent") is False and forget("absent", 4) is False
    with sqlite3.connect(db) as sql:
        sql.execute("UPDATE flows_time_travel_fork_intents SET reserved_at_ms=100 WHERE child_run_id=?", (first,))
    assert abandon(100) == []
    assert renew(first) is True
    assert abandon(101) == []
    with sqlite3.connect(db) as sql:
        sql.execute("""UPDATE flows_time_travel_fork_intents
            SET reserved_at_ms=100,reclaimed_at_ms=? WHERE child_run_id=?""", (safe - 2, first))
        sql.execute("UPDATE flows_time_travel_fork_intents SET reserved_at_ms=101 WHERE child_run_id=?",
                    ("root:雪:fork:42:3",))
    [claim] = abandon(101)
    assert claim == {"childRunId": first, "parentRunId": "root:雪", "parentSeq": 42,
                     "reservedAtMs": 100, "reclaimedAtMs": safe - 1}
    # A later sweep claims the same outstanding lane and invalidates the old
    # acknowledgment, even when the system wall clock is behind both stamps.
    [newer] = abandon(0)
    assert newer["reclaimedAtMs"] == safe
    assert forget(first, claim["reclaimedAtMs"]) is False
    assert renew(first, error="fence_lost") is None
    abandon(102, error="persistence_failed")
    with sqlite3.connect(db) as sql:
        assert sql.execute("""SELECT reclaimed_at_ms FROM flows_time_travel_fork_intents
            WHERE child_run_id='root:雪:fork:42:3'""").fetchone() == (None,)
    assert forget(first, newer["reclaimedAtMs"]) is True
    assert forget(first, newer["reclaimedAtMs"]) is False
    assert renew(first, error="fence_lost") is None
    assert abandon(0) == []
    assert reserve() == "root:雪:fork:42:18"

print("Fork reservations passed concurrent identity allocation, strict expiry, monotonic claims, and stale acknowledgment refusal.")
