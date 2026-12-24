"""Check the native cache lookup against the pinned head and provenance ledger."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()


def lookup(path, key, *, error=None, snapshot=False, **options):
    args = [binary, "step-cache", "get", path, "--json"]
    if snapshot:
        args.append("--snapshot")
    proc = subprocess.run(args, input=json.dumps({"keyDigest": key, **options}).encode(),
                          capture_output=True, timeout=20)
    if error:
        assert proc.returncode == 1 and not proc.stdout and json.loads(proc.stderr)["error"] == error, proc
        return None
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)["entry"]


def row(key, result, created, run, seq):
    return key, json.dumps(result), '{"origin":"fixture"}', created, run, seq


with tempfile.TemporaryDirectory(prefix="smithers-step-cache-") as scratch:
    path = Path(scratch).resolve() / "cache.sqlite"
    with sqlite3.connect(path) as writer:
        columns = """
            key_digest TEXT NOT NULL CHECK (length(key_digest) > 0),
            result_json TEXT NOT NULL CHECK (json_valid(result_json)),
            meta_json TEXT NOT NULL CHECK (json_valid(meta_json)),
            created_at_ms INTEGER NOT NULL CHECK (typeof(created_at_ms) = 'integer' AND created_at_ms BETWEEN 0 AND 9007199254740991),
            recorded_run_id TEXT NOT NULL CHECK (length(recorded_run_id) > 0),
            recorded_event_seq INTEGER NOT NULL CHECK (typeof(recorded_event_seq) = 'integer' AND recorded_event_seq BETWEEN 0 AND 9007199254740991)
        """
        writer.execute(f"CREATE TABLE flows_step_cache ({columns}, PRIMARY KEY (key_digest))")
        writer.execute(f"CREATE TABLE flows_step_cache_recorded ({columns}, PRIMARY KEY (key_digest, recorded_run_id, recorded_event_seq))")
        stamp = time.time_ns() // 1_000_000
        old = "archive-雪\n\u0001"
        writer.execute("INSERT INTO flows_step_cache VALUES (?, ?, ?, ?, ?, ?)", row("compile_1", {"new": True}, stamp + 10000, "new", 22))
        writer.execute("INSERT INTO flows_step_cache_recorded VALUES (?, ?, ?, ?, ?, ?)", row("compile_1", {"old": True}, 1, old, 0))
        writer.commit()

        assert lookup(path, "missing") is None
        current = lookup(path, "compile_1")
        assert current == {"keyDigest": "compile_1", "result": {"new": True}, "meta": {"origin": "fixture"},
                           "createdAtMs": stamp + 10000, "recordedRunId": "new", "recordedEventSeq": 22}
        provenance = {"runId": old, "eventSeq": 0}
        recorded = lookup(path, "compile_1", recordedBy=provenance)
        assert recorded["result"] == {"old": True} and recorded["recordedRunId"] == old
        assert lookup(path, "compile_1", recordedBy=provenance, maxAgeMs=2000) is None
        assert lookup(path, "compile_1", recordedBy={"runId": old, "eventSeq": 1}, maxAgeMs=2000) == current
        assert lookup(path, "compile_1", snapshot=True) == current

        for key in ("", "a/b", "x" * 257, "雪", ".."):
            lookup(path, key, error="invalid_cache")
        lookup(path, "compile_1", maxAgeMs=9007199254740992, error="invalid_cache")
        lookup(path, "compile_1", recordedBy={"runId": "bad\0run", "eventSeq": 0}, error="invalid_cache")
        lookup(path, "compile_1", recordedBy={"runId": "🧪" * 513, "eventSeq": 0}, error="invalid_cache")

        writer.execute("UPDATE flows_step_cache_recorded SET result_json = '1e999' WHERE key_digest = 'compile_1'")
        writer.execute("INSERT INTO flows_step_cache VALUES (?, ?, ?, ?, ?, ?)",
                       row("oversize", "x" * (4 * 1024 * 1024), 1, "archive", 53))
        writer.commit()
        lookup(path, "compile_1", recordedBy=provenance, maxAgeMs=0, error="decode_failed")
        lookup(path, "oversize", error="decode_failed")
        assert lookup(path, "compile_1") == current

        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE flows_step_cache SET result_json = '[42]' WHERE key_digest = 'compile_1'")
        assert lookup(path, "compile_1") == current
        writer.commit()
        assert lookup(path, "compile_1")["result"] == [42]

print("Step cache passed pinned ledger precedence, expiration, row validation, and concurrent WAL reads.")
