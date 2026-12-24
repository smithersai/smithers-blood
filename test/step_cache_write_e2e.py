"""Drive cache writes, immutable provenance, fenced reclamation, and rollback."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()


def command(path, verb, body, error=None):
    proc = subprocess.run([binary, "step-cache", verb, path, "--json"], input=json.dumps(body).encode(),
                          capture_output=True, timeout=20)
    if error:
        assert proc.returncode == 1 and not proc.stdout and json.loads(proc.stderr)["error"] == error, proc
        return None
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def entry(key, result, stamp, run, seq=0):
    return {"keyDigest": key, "result": result, "meta": {"owner": run}, "createdAtMs": stamp,
            "recordedRunId": run, "recordedEventSeq": seq}


with tempfile.TemporaryDirectory(prefix="smithers-step-cache-write-") as scratch:
    path = Path(scratch).resolve() / "cache.sqlite"
    with sqlite3.connect(path) as writer:
        writer.executescript((Path(__file__).with_name("fixtures") / "step_cache.sql").read_text())
        writer.execute("PRAGMA journal_mode=WAL")
        stamp = time.time_ns() // 1_000_000
        prior = entry("build", {"b": 2, "a": [1, None]}, 1, "parent")
        same = {**prior, "result": {"a": [1, None], "b": 2}}
        other = entry("build", {"new": 0}, stamp + 10000, "child", 3)
        assert command(path, "put", prior) == {"_tag": "Inserted"}
        assert command(path, "put", same) == {"_tag": "ExistingSame"}
        assert command(path, "put", {**prior, "meta": {"different": True}}) == {"_tag": "Conflict"}
        assert command(path, "put", other) == {"_tag": "Conflict"}
        child = {"runId": "child", "eventSeq": 3}
        parent = {"runId": "parent", "eventSeq": 0}
        assert command(path, "get", {"keyDigest": "build", "recordedBy": child})["entry"] == other
        assert command(path, "get", {"keyDigest": "build"})["entry"] == prior
        assert writer.execute("SELECT result_json FROM flows_step_cache WHERE key_digest = 'build'").fetchone() == ('{"a":[1,null],"b":2}',)

        imported = entry("shared", None, stamp + 10000, "remote")
        assert command(path, "import-head", imported) == {"_tag": "Inserted"}
        assert writer.execute("SELECT count(*) FROM flows_step_cache_recorded WHERE key_digest = 'shared'").fetchone() == (0,)
        assert command(path, "get", {"keyDigest": "shared", "recordedBy": child})["entry"] == imported
        assert command(path, "evict", {"keyDigest": "build", "ifRecordedBy": child}) == {"deleted": False}
        assert command(path, "evict", {"keyDigest": "build", "ifRecordedBy": parent}) == {"deleted": True}
        assert command(path, "put", {**prior, "createdAtMs": 2}) == {"_tag": "Conflict"}
        assert command(path, "get", {"keyDigest": "build"})["entry"] is None
        assert command(path, "put", same) == {"_tag": "Inserted"}
        assert command(path, "sweep-expired", {"olderThanMs": 1000}) == {"deleted": 1}
        assert command(path, "get", {"keyDigest": "build", "recordedBy": parent})["entry"] == prior

        writer.executescript("""
            CREATE TRIGGER reject_head BEFORE INSERT ON flows_step_cache
            WHEN NEW.key_digest = 'rollback'
            BEGIN SELECT RAISE(ABORT, 'fixture refuses to publish the head'); END;
        """)
        command(path, "put", entry("rollback", 18, stamp, "test"), error="constraint")
        assert writer.execute("SELECT count(*) FROM flows_step_cache_recorded WHERE key_digest = 'rollback'").fetchone() == (0,)
        writer.execute("DROP TRIGGER reject_head")
        writer.commit()

        bids = [entry("concurrent", index, stamp, f"worker-{index}") for index in range(16)]
        with ThreadPoolExecutor(max_workers=8) as workers:
            outcomes = list(workers.map(lambda value: command(path, "put", value)["_tag"], bids))
        assert outcomes.count("Inserted") == 1 and outcomes.count("Conflict") == 15, outcomes
        head = command(path, "get", {"keyDigest": "concurrent"})["entry"]
        assert head == bids[outcomes.index("Inserted")]
        assert writer.execute("SELECT count(*) FROM flows_step_cache_recorded WHERE key_digest = 'concurrent'").fetchone() == (16,)

        candidate = {"keyDigest": "build", "recordedRunId": "parent", "recordedEventSeq": 0}
        lost = {"keyDigest": "missing", "recordedRunId": "lost", "recordedEventSeq": 3}
        all_heads = writer.execute("SELECT * FROM flows_step_cache ORDER BY key_digest").fetchall()
        command(path, "rebuild-heads", [candidate, {**candidate, "recordedRunId": "child"}], error="invalid_cache")
        assert writer.execute("SELECT * FROM flows_step_cache ORDER BY key_digest").fetchall() == all_heads
        writer.executescript("""
            CREATE TRIGGER reject_rebuild BEFORE INSERT ON flows_step_cache
            WHEN NEW.key_digest = 'build'
            BEGIN SELECT RAISE(ABORT, 'fixture refuses to rebuild the head'); END;
        """)
        command(path, "rebuild-heads", [candidate], error="constraint")
        assert writer.execute("SELECT * FROM flows_step_cache ORDER BY key_digest").fetchall() == all_heads
        writer.execute("DROP TRIGGER reject_rebuild")
        writer.commit()
        ledger_count, = writer.execute("SELECT count(*) FROM flows_step_cache_recorded").fetchone()
        assert command(path, "rebuild-heads", [lost, candidate]) == {"written": 1}
        assert command(path, "get", {"keyDigest": "build"})["entry"] == prior
        assert command(path, "get", {"keyDigest": "shared"})["entry"] is None
        assert writer.execute("SELECT count(*) FROM flows_step_cache_recorded").fetchone() == (ledger_count,)

print("Step cache writes passed canonical arbitration, head-only imports, fenced eviction, rebuild rollback, and 16 concurrent writers.")
