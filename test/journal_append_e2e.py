"""Fence precedence, durable receipt identity and retired producer floors."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
run = "append-🚀"
source = "fixture-source"
owner = {"hostId": "fixture-host", "pid": 88, "nonce": "fixture-incarnation"}


def append(db, seq, payload, *, identity=owner, error=None, event_type="fixture.event", dedupe="content"):
    event = {"sourceId": source, "eventType": event_type, "payload": payload, "dedupe": dedupe}
    if seq is not None:
        event["sourceSeq"] = seq
    completed = subprocess.run(
        [binary, "journal", "append", run, "--state", db, "--json"],
        input=json.dumps({"owner": identity, "event": event}, ensure_ascii=False).encode(),
        capture_output=True, timeout=15,
    )
    assert b"synthetic-value" not in completed.stdout + completed.stderr
    if error:
        assert completed.returncode == 1 and not completed.stdout, completed
        assert json.loads(completed.stderr)["error"] == error, completed
        return None
    assert completed.returncode == 0 and not completed.stderr, completed
    return json.loads(completed.stdout)


def stored(peer, seq):
    return peer.execute("""SELECT event_id, seq, payload_json, meta_json FROM flows_journal_events
        WHERE run_id = ? AND source_id = ? AND source_seq = ?""", (run, source, seq)).fetchone()


def checkpoint(db, seq, state, *, identity=owner, error=None):
    result = subprocess.run(
        [binary, "journal", "save-checkpoint", run, "--state", db, "--json"],
        input=json.dumps({"owner": identity, "seq": seq, "state": state}, ensure_ascii=False).encode(),
        capture_output=True, timeout=15,
    )
    if error:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="smithers-journal-append-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        peer.execute("""INSERT INTO flows_consensus_leases
            (run_id, owner_host_id, owner_pid, owner_nonce, granted_at_ms, heartbeat_at_ms)
            VALUES (?, ?, ?, ?, 10, 10)""", (run, *owner.values()))
        peer.commit()

        payload = {"z": 1.0, "2": "second", "10": None, "nested": {"apiKey": "synthetic-value"},
                   "text": ["--token", "synthetic-value", "✓"], "budget": {"maxTokens": 8000}}
        accepted = append(db, 7, payload)
        assert accepted == {"_tag": "Accepted", "seq": 0, "sourceSeq": 7}
        event_id, first_seq, contents, meta = stored(peer, 7)
        run_length = len(run.encode("utf-16-le")) // 2
        assert event_id == f"flows:event:{run_length}:{run}{len(source)}:{source}7"
        assert contents == '{"2":"second","10":null,"budget":{"maxTokens":8000},"nested":{"apiKey":"[REDACTED]"},"text":["--token","[REDACTED]","✓"],"z":1}'
        assert meta == "null"
        state = {"token": "fixture-private-state", "work": ["雪", 4]}
        checkpoint(db, 44, state, error={"error": "checkpoint_invalid"})
        checkpoint(db, 0, state, identity={**owner, "nonce": "stale"}, error={"error": "fence_lost"})
        saved = checkpoint(db, 0, state)
        assert saved == {"runId": run, "seq": 0, "state": state, "createdAtMs": saved["createdAtMs"], "compactedAtMs": None}
        peer.executescript("""
            CREATE TRIGGER reject_checkpoint AFTER UPDATE ON flows_journal_checkpoints
            BEGIN SELECT RAISE(ABORT, 'fixture refuses checkpoint'); END;
        """)
        checkpoint(db, 0, None, error={"error": "sink_failed", "stage": "step", "sqliteCode": 1811})
        assert json.loads(peer.execute("SELECT state_json FROM flows_journal_checkpoints WHERE run_id = ? AND seq = 0",
                                      (run,)).fetchone()[0]) == state
        peer.execute("DROP TRIGGER reject_checkpoint")
        peer.commit()
        assert checkpoint(db, 0, None)["state"] is None
        payload["nested"]["apiKey"] = "synthetic-value-changed"
        assert append(db, 7, payload) == {"_tag": "Duplicate", "seq": 0, "sourceSeq": 7, "status": "committed"}
        append(db, 7, {"changed": True}, error="idempotency_conflict")
        assert append(db, 7, {"changed": True}, dedupe="identity")["_tag"] == "Duplicate"
        append(db, 7, payload, identity={**owner, "nonce": "old-incarnation"}, error="fence_lost")
        append(db, 8, payload, identity={**owner, "pid": 89}, error="fence_lost")
        assert stored(peer, 8) is None

        fingerprint = hashlib.sha256(json.dumps(["fixture.event", contents, meta], ensure_ascii=False,
                                                separators=(",", ":")).encode()).hexdigest()
        peer.execute("INSERT INTO flows_journal_dedup VALUES (?, ?, 7, ?, ?, ?)", (run, source, event_id, first_seq, fingerprint))
        peer.execute("DELETE FROM flows_journal_events WHERE run_id = ?", (run,))
        peer.execute("DELETE FROM flows_journal_checkpoints WHERE run_id = ?", (run,))
        peer.execute("INSERT INTO flows_journal_checkpoints VALUES (?, 12, '{}', 1, 1)", (run,))
        peer.execute("INSERT INTO flows_journal_events VALUES (?, 12, 'fixture:survivor', 'fixture-floor', 0, 1, 'fixture.floor', 'null', 'null')", (run,))
        peer.commit()
        checkpoint(db, 12, {"changed": True}, error={"error": "checkpoint_invalid", "checkpointSeq": 12})
        checkpoint(db, 0, {"changed": True}, error={"error": "checkpoint_invalid"})
        assert append(db, 7, payload) == {"_tag": "Duplicate", "seq": 0, "sourceSeq": 7, "status": "committed"}
        append(db, 7, payload, event_type="different", error="idempotency_conflict")
        assert append(db, None, {"pinned": True}) == {"_tag": "Accepted", "seq": 13, "sourceSeq": 8}

        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda index: append(db, None, {"index": index}), range(16)))
        assert {r["_tag"] for r in receipts} == {"Accepted"}
        assert sorted(r["seq"] for r in receipts) == list(range(14, 30))
        assert sorted(r["sourceSeq"] for r in receipts) == list(range(9, 25))

        peer.executescript("""
            CREATE TRIGGER reject_append AFTER INSERT ON flows_journal_events
            WHEN NEW.event_type = 'fixture.rejected'
            BEGIN SELECT RAISE(ABORT, 'fixture refuses publication'); END;
        """)
        append(db, None, {"note": "Bearer\tsynthetic-value"}, event_type="fixture.rejected", error="sink_failed")
        assert stored(peer, 25) is None
        assert append(db, None, {"note": "Bearer\tsynthetic-value"}) == {"_tag": "Accepted", "seq": 30, "sourceSeq": 25}
        assert stored(peer, 25)[2] == '{"note":"[REDACTED]"}'

        append(db, 9007199254740991, None, error="invalid_event")
        peer.execute("UPDATE flows_journal_checkpoints SET seq = 9007199254740990 WHERE run_id = ?", (run,))
        peer.commit()
        append(db, 44, None, error="sequence_conflict")
        assert stored(peer, 44) is None
        assert peer.execute("SELECT COUNT(*) FROM flows_journal_events WHERE run_id = ?", (run,)).fetchone() == (19,)

print("Durable journal append passed fence, deduplication, compaction floor, redaction and concurrent allocation fixtures.")
