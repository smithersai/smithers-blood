"""Exercise transactional compaction, replay, compaction receipts and retry interoperability."""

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
run = "compact-雪"
owner = {"hostId": "test-host", "pid": 13, "nonce": "fixture-owner"}


def journal(verb, *, input=None, args=(), run_id=run, error=None):
    result = subprocess.run(
        [binary, "journal", verb, run_id, "--state", db, "--json", *args],
        input=json.dumps(input, ensure_ascii=False).encode() if input is not None else b"",
        capture_output=True, timeout=20,
    )
    if error:
        assert result.returncode == 1 and not result.stdout, result
        detail = json.loads(result.stderr)
        assert detail["error"] == error, result
        return detail
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def append(source, payload, source_seq=None, *, run_id=run, error=None):
    event = {"sourceId": source, "eventType": "fixture.test", "payload": payload}
    if source_seq is not None:
        event["sourceSeq"] = source_seq
    return journal("append", input={"owner": owner, "event": event}, run_id=run_id, error=error)


def auto(run_id, source_seq, threshold, capture_seq, error=None):
    return journal("append", run_id=run_id, input={
        "owner": owner,
        "event": {"sourceId": "auto-fixture", "sourceSeq": source_seq, "eventType": "fixture.auto", "payload": source_seq},
        "compaction": {"entryThreshold": threshold, "captureSeq": capture_seq, "state": {"at": capture_seq}},
    }, error=error)


def compact(up_to=None, *, error=None, who=owner):
    request = {"owner": who}
    if up_to is not None:
        request["upTo"] = up_to
    return journal("compact", input=request, error=error)


def all_sizes(peer):
    return tuple(peer.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id = ?", (run,)).fetchone()[0]
                 for table in ("flows_journal_events", "flows_journal_dedup", "flows_journal_checkpoints"))


with tempfile.TemporaryDirectory(prefix="smithers-compaction-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        other = "other-🚀"
        peer.executemany("""INSERT INTO flows_consensus_leases
            (run_id, owner_host_id, owner_pid, owner_nonce, granted_at_ms, heartbeat_at_ms)
            VALUES (?, ?, ?, ?, 10, 10)""", [(value, *owner.values()) for value in (run, other)])
        peer.commit()

        assert compact(error="fence_lost", who={**owner, "nonce": "old"}) == {"error": "fence_lost"}
        assert compact(error="checkpoint_invalid") == {"error": "checkpoint_invalid"}
        early = append("only-early-雪", {"z": "snow雪\nquote\"", "a": [True, None]}, 950)
        assert early["seq"] == 0
        assert append("peer", None, run_id=other)["seq"] == 0
        journal("save-checkpoint", input={"owner": owner, "seq": 0, "state": {"begin": True}})
        assert compact() == {"runId": run, "checkpointSeq": 0, "deleted": 0}
        peer.executemany("""INSERT INTO flows_journal_events
            (run_id, seq, event_id, source_id, source_seq, emitted_at_ms, event_type, payload_json, meta_json)
            VALUES (?, ?, ?, 'bulk-🚀', ?, 1, 'fixture.bulk', ?, 'null')""",
                         [(run, n, f"fixture:bulk:{n}", n, json.dumps({"index": n, "mark": "雪"}, ensure_ascii=False))
                          for n in range(1, 309)])
        peer.commit()
        for seq in (133, 306):
            journal("save-checkpoint", input={"owner": owner, "seq": seq, "state": {"resumeAt": seq}})
        assert all_sizes(peer) == (309, 0, 3)

        peer.executescript("""
            CREATE TRIGGER refuse_floor AFTER UPDATE OF compacted_at_ms ON flows_journal_checkpoints
            WHEN NEW.seq = 306 BEGIN SELECT RAISE(ABORT, 'fixture rejects floor'); END;
        """)
        compact(306, error="sink_failed")
        assert all_sizes(peer) == (309, 0, 3)
        peer.executescript("""
            DROP TRIGGER refuse_floor;
            CREATE TRIGGER keep_event BEFORE DELETE ON flows_journal_events
            WHEN OLD.seq = 1 BEGIN SELECT RAISE(IGNORE); END;
        """)
        compact(306, error="sequence_conflict")
        assert all_sizes(peer) == (309, 0, 3)
        peer.execute("DROP TRIGGER keep_event")
        peer.commit()

        doomed = peer.execute("""SELECT seq, event_id, source_id, source_seq, event_type, payload_json, meta_json
            FROM flows_journal_events WHERE run_id = ? AND seq < 306 ORDER BY seq""", (run,)).fetchall()
        peer.execute("BEGIN")
        assert all_sizes(peer) == (309, 0, 3)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: compact(306), range(2)))
        assert sorted(result["deleted"] for result in results) == [0, 306]
        assert all(result["checkpointSeq"] == 306 for result in results)
        assert all_sizes(peer) == (309, 0, 3)
        peer.commit()
        assert all_sizes(peer) == (3, 306, 1)
        for archived, live in zip(peer.execute("""SELECT seq, event_id, source_id, source_seq, content_hash
                FROM flows_journal_dedup WHERE run_id = ? ORDER BY seq""", (run,)), doomed, strict=True):
            seq, event_id, source_id, source_seq, event_type, payload, meta = live
            encoded = json.dumps([event_type, payload, meta], separators=(",", ":"), ensure_ascii=False).encode()
            assert archived == (seq, event_id, source_id, source_seq, hashlib.sha256(encoded).hexdigest())
        assert peer.execute("SELECT seq FROM flows_journal_events WHERE run_id = ? ORDER BY seq", (other,)).fetchall() == [(0,)]
        assert journal("entries", error="compacted") == {"error": "compacted", "checkpointSeq": 306}
        replay = journal("entries", args=("--after", "305"))
        assert [entry["seq"] for entry in replay["entries"]] == [306, 307, 308]
        latest = journal("checkpoint")["checkpoint"]
        assert latest["state"] == {"resumeAt": 306} and latest["compactedAtMs"] is not None
        repeat = append("only-early-雪", {"z": "snow雪\nquote\"", "a": [True, None]}, 950)
        assert repeat == {"_tag": "Duplicate", "seq": 0, "sourceSeq": 950, "status": "committed"}
        append("only-early-雪", {"different": True}, 950, error="idempotency_conflict")
        new = append("only-early-雪", "after compaction")
        assert new == {"_tag": "Accepted", "seq": 309, "sourceSeq": 951}
        assert compact() == {"runId": run, "checkpointSeq": 306, "deleted": 0}

        automatic = "automatic-snow-雪"
        peer.execute("""INSERT INTO flows_consensus_leases
            (run_id, owner_host_id, owner_pid, owner_nonce, granted_at_ms, heartbeat_at_ms)
            VALUES (?, ?, ?, ?, 10, 10)""", (automatic, *owner.values()))
        peer.commit()
        auto(automatic, 0, 0, 0, error="invalid_event")
        assert peer.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = ?", (automatic,)).fetchone() == (0,)
        initial = auto(automatic, 0, 2, 0)
        assert initial["receipt"] == {"_tag": "Accepted", "seq": 0, "sourceSeq": 0}
        assert initial["maintenance"] == {"status": "skipped", "reason": "threshold_or_floor"}
        deferred = auto(automatic, 1, 2, 0)
        assert deferred["maintenance"] == {"status": "deferred", "reason": "capture_not_available", "checkpointSeq": 1}
        assert journal("checkpoint", run_id=automatic) == {"checkpoint": None}

        peer.executescript("""
            CREATE TRIGGER refuse_automatic_floor AFTER UPDATE OF compacted_at_ms ON flows_journal_checkpoints
            WHEN NEW.run_id = 'automatic-snow-雪' BEGIN SELECT RAISE(ABORT, 'fixture refuses automatic floor'); END;
        """)
        refused = auto(automatic, 2, 2, 2)
        assert refused["receipt"]["_tag"] == "Accepted" and refused["maintenance"]["reason"] == "sink_failed"
        assert refused["maintenance"]["sqliteCode"] & 255 == 19
        assert [entry["seq"] for entry in journal("entries", run_id=automatic)["entries"]] == [0, 1, 2]
        assert journal("checkpoint", run_id=automatic) == {"checkpoint": None}
        assert peer.execute("SELECT count(*) FROM flows_journal_dedup WHERE run_id = ?", (automatic,)).fetchone() == (0,)
        peer.execute("DROP TRIGGER refuse_automatic_floor")
        peer.commit()

        duplicate = auto(automatic, 2, 2, 2)
        assert duplicate["receipt"]["_tag"] == "Duplicate"
        assert duplicate["maintenance"] == {"status": "skipped", "reason": "duplicate"}
        advanced = auto(automatic, 3, 2, 3)
        assert advanced["maintenance"] == {"status": "compacted",
            "compacted": {"runId": automatic, "checkpointSeq": 3, "deleted": 3}}
        stored = journal("checkpoint", run_id=automatic)["checkpoint"]
        assert stored["state"] == {"at": 3} and stored["compactedAtMs"] is not None
        assert journal("entries", run_id=automatic, error="compacted")["checkpointSeq"] == 3
        assert auto(automatic, 0, 1, 3)["maintenance"] == {"status": "skipped", "reason": "duplicate"}
        assert [entry["seq"] for entry in journal("entries", run_id=automatic, args=("--after", "2"))["entries"]] == [3]


print("Journal compaction passed WAL isolation, competing compactors, rollback, 306 retry fingerprints, and post-commit automatic maintenance.")
