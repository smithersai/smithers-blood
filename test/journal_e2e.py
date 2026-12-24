"""File-backed journal pagination and compaction with an independent oracle."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 43075
schema = """
CREATE TABLE flows_journal_events (
    run_id TEXT NOT NULL, seq INTEGER NOT NULL, event_id TEXT NOT NULL UNIQUE,
    source_id TEXT NOT NULL, source_seq INTEGER NOT NULL, emitted_at_ms INTEGER NOT NULL,
    event_type TEXT NOT NULL, payload_json TEXT NOT NULL, meta_json TEXT NOT NULL,
    PRIMARY KEY (run_id, seq), UNIQUE (run_id, source_id, source_seq)
);
CREATE INDEX flows_journal_events_run_event_type_idx ON flows_journal_events (run_id, event_type, seq);
CREATE TABLE flows_journal_checkpoints (
    run_id TEXT NOT NULL, seq INTEGER NOT NULL, state_json TEXT NOT NULL,
    created_at_ms INTEGER NOT NULL, compacted_at_ms INTEGER,
    PRIMARY KEY (run_id, seq)
);
"""


def entries(db, run, *flags, error=None):
    proc = subprocess.run(
        [binary, "journal", "entries", run, "--state", db, "--json", *flags],
        capture_output=True, timeout=15,
    )
    assert b"private-checkpoint-state" not in proc.stdout + proc.stderr, proc
    if error:
        assert proc.returncode == 1 and not proc.stdout, proc
        got = json.loads(proc.stderr)
        assert got == ({"error": error} if isinstance(error, str) else error), proc
        return None
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def checkpoint(db, run, error=None):
    proc = subprocess.run([binary, "journal", "checkpoint", run, "--state", db, "--json"],
                          capture_output=True, timeout=8)
    if error:
        assert proc.returncode == 1 and not proc.stdout, proc
        assert json.loads(proc.stderr) == {"error": error}, proc
        return None
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)["checkpoint"]


def insert(db, run, seq, kind, payload, meta="null"):
    source = "fixture-source"
    event_id = f"flows:event:{len(run.encode('utf-16-le')) // 2}:{run}{len(source)}:{source}{seq}"
    db.execute("INSERT INTO flows_journal_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (run, seq, event_id, source, seq, 1400 + seq, kind, payload, meta))
    return {"runId": run, "seq": seq, "eventId": event_id, "sourceId": source, "sourceSeq": seq,
            "emittedAtMs": 1400 + seq, "eventType": kind, "payload": json.loads(payload), "meta": json.loads(meta)}


with tempfile.TemporaryDirectory(prefix="smithers-journal-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        peer.executescript(schema)
        peer.execute("PRAGMA journal_mode=WAL")
        run = "main-🚀"
        companion = "flows.companion/run-store/" + hashlib.sha256(run.encode()).hexdigest()
        records = [insert(peer, run, seq, f"type-{seq % 4}", json.dumps({"item": [seq, "雪"]}), "[null,true]")
                   for seq in range(0, 96, 2)]
        claim = insert(peer, companion, 0, "flows.consensus.claimed", json.dumps({"runId": run}))
        peer.execute("INSERT INTO flows_journal_checkpoints VALUES (?, 60, ?, 1, NULL)",
                     (run, '"private-checkpoint-state"'))
        peer.commit()
        assert entries(db, "missing") == {"entries": [], "hasMore": False}
        assert entries(db, run, "--companion", "run-store") == {"entries": [claim], "hasMore": False}
        assert entries(db, run, "--event-type", "type-2' OR 1=1 --") == {"entries": [], "hasMore": False}
        assert entries(db, run, "--limit", "1") == {"entries": records[:1], "hasMore": True}
        assert entries(db, run, "--after", "9007199254740990") == {"entries": [], "hasMore": False}
        entries(db, run, "--after", "9007199254740991", error="invalid_event")
        assert checkpoint(db, "missing") is None
        assert checkpoint(db, run) == {"runId": run, "seq": 60, "state": "private-checkpoint-state",
                                       "createdAtMs": 1, "compactedAtMs": None}

        rng = random.Random(seed)
        for _ in range(144):
            after = rng.choice([None, *range(100)])
            desc = rng.choice((True, False))
            kinds = rng.sample(["type-0", "type-1", "type-2", "type-3"], rng.randrange(5))
            limit = rng.randrange(1, 33)
            expected = [record for record in records
                        if (after is None or record["seq"] > after) and (not kinds or record["eventType"] in kinds)]
            expected.sort(key=lambda record: record["seq"], reverse=desc)
            flags = ["--limit", str(limit), "--order", "desc" if desc else "asc"]
            if after is not None:
                flags.extend(("--after", str(after)))
            for kind in kinds:
                flags.extend(("--event-type", kind))
            assert entries(db, run, *flags) == {"entries": expected[:limit], "hasMore": len(expected) > limit}

        peer.execute("UPDATE flows_journal_checkpoints SET compacted_at_ms = 2 WHERE run_id = ?", (run,))
        peer.execute("DELETE FROM flows_journal_events WHERE run_id = ? AND seq < 60", (run,))
        peer.commit()
        compacted = {"error": "compacted", "checkpointSeq": 60}
        entries(db, run, error=compacted)
        entries(db, run, "--after", "58", error=compacted)
        entries(db, run, "--order", "desc", "--limit", "18", error=compacted)
        entries(db, run, "--order", "desc", "--limit", "17", "--event-type", "type-0", error=compacted)
        assert entries(db, run, "--order", "desc", "--limit", "1") == {"entries": records[-1:], "hasMore": True}
        assert entries(db, run, "--after", "59") == {"entries": records[30:], "hasMore": False}
        assert checkpoint(db, run)["compactedAtMs"] == 2
        peer.execute("INSERT INTO flows_journal_checkpoints VALUES (?, 80, ?, 3, NULL)", (run, '{"ready":true}'))
        peer.commit()
        assert checkpoint(db, run) == {"runId": run, "seq": 80, "state": {"ready": True},
                                       "createdAtMs": 3, "compactedAtMs": None}
        entries(db, run, "--after", "58", error=compacted)
        entries(db, run, "--limit", "10001", error="invalid_event")
        entries(db, run, *(part for _ in range(65) for part in ("--event-type", "type-0")), error="invalid_event")

        peer.execute("BEGIN IMMEDIATE")
        try:
            insert(peer, run, 100, "private-uncommitted", "{}")
            assert entries(db, run, "--after", "94") == {"entries": [], "hasMore": False}
        finally:
            peer.rollback()

        insert(peer, "broken", 0, "type-0", "true")
        peer.execute("UPDATE flows_journal_events SET payload_json = ? WHERE run_id = 'broken'", ("true\0ignored",))
        peer.commit()
        entries(db, "broken", error="decode_failed")
        for invalid in ("[1,]", "/* comment */ null", "{'key':1}", "[Infinity]", "[0x10]", '"raw\nnewline"'):
            peer.execute("UPDATE flows_journal_events SET payload_json = ? WHERE run_id = 'broken'", (invalid,))
            peer.commit()
            entries(db, "broken", error="decode_failed")
        for valid in (r'"\ud800"', '  {"duplicate":1,"duplicate":2}', "1e999", "[" * 128 + "null" + "]" * 128):
            peer.execute("UPDATE flows_journal_events SET payload_json = ? WHERE run_id = 'broken'", (valid,))
            peer.commit()
            assert entries(db, "broken")["entries"][0]["payload"] == json.loads(valid)
        insert(peer, "sentinel", 0, "type-0", "null")
        peer.execute("UPDATE flows_journal_events SET source_seq = 9007199254740991 WHERE run_id = 'sentinel'")
        peer.commit()
        entries(db, "sentinel", error="decode_failed")

        # Each payload fits the per-entry cap. The combined page exceeds it.
        huge = '"' + "a" * (9 * 1024 * 1024) + '"'
        for seq in range(4):
            insert(peer, "large", seq, "type-0", huge)
        peer.commit()
        entries(db, "large", "--event-type", "type-0", error="page_byte_limit")
        insert(peer, "over-entry", 0, "type-0", huge, huge)
        peer.execute("INSERT INTO flows_journal_checkpoints VALUES ('over-checkpoint', 0, ?, 1, 2)",
                     ('"' + "a" * (16 * 1024 * 1024) + '"',))
        peer.commit()
        entries(db, "over-entry", "--limit", "1", error="entry_byte_limit")
        checkpoint(db, "over-checkpoint", error="checkpoint_byte_limit")

    damaged = db.with_name("damaged.sqlite")
    with closing(sqlite3.connect(damaged)) as peer:
        peer.executescript(schema.replace("payload_json TEXT NOT NULL", "payload_json TEXT")
                           .replace("state_json TEXT NOT NULL", "state_json TEXT"))
        peer.execute("INSERT INTO flows_journal_events VALUES ('null', 0, 'fixture-id', 'source', 0, 0, 'type', NULL, 'null')")
        peer.execute("INSERT INTO flows_journal_checkpoints VALUES ('null', 0, NULL, 0, NULL)")
        peer.commit()
        entries(damaged, "null", error="decode_failed")
        checkpoint(damaged, "null", error="decode_failed")

print(f"Journal entries passed 144 generated queries (seed {seed}), compaction, WAL isolation and byte limits.")
