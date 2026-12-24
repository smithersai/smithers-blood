"""Observe committed journal history across processes and reconnect after compaction."""

from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
from queue import Empty, Queue
import signal
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
run = "follow-雪🚀"
owner = {"hostId": "test-host", "pid": 13, "nonce": "fixture-owner"}


def command(db, verb, run_id=run, args=(), source=None):
    return subprocess.run(
        [binary, "journal", verb, run_id, "--state", db, "--json", *args],
        input=json.dumps(source).encode() if source is not None else b"",
        capture_output=True, timeout=20,
    )


def request(db, verb, source):
    result = command(db, verb, source={"owner": owner, **source})
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def append(db, payload):
    return request(db, "append", {"event": {
        "sourceId": "live-source", "eventType": "fixture.live", "payload": payload,
    }})["seq"]


def insert(peer, stream, seq, payload, meta="null"):
    peer.execute("""INSERT INTO flows_journal_events
        (run_id, seq, event_id, source_id, source_seq, emitted_at_ms, event_type, payload_json, meta_json)
        VALUES (?, ?, ?, 'fixture-source', ?, 1, 'fixture.seed', ?, ?)""",
                 (stream, seq, f"fixture:{stream}:{seq}", seq, payload, meta))


@contextmanager
def follow(db, *args, run_id=run):
    with subprocess.Popen(
        [binary, "journal", "follow", run_id, "--state", db, "--json", *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as proc:
        lines = Queue()

        def collect_lines():
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        reader = Thread(target=collect_lines)
        reader.start()
        try:
            yield proc, lines
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
            reader.join(timeout=10)
            assert not reader.is_alive()


def entry(lines):
    line = lines.get(timeout=20)
    assert line is not None
    assert line.endswith(b"\n") and b"\r" not in line
    return json.loads(line)


def quiet(lines, duration=1.25):
    try:
        unexpected = lines.get(timeout=duration)
    except Empty:
        return
    raise AssertionError(f"Unexpected journal output while idle: {unexpected!r}")


def compacted(proc, lines, sequence):
    assert lines.get(timeout=10) is None
    assert proc.wait(timeout=10) == 1
    assert json.loads(proc.stderr.read()) == {"error": "compacted", "checkpointSeq": sequence}


with tempfile.TemporaryDirectory(prefix="smithers-journal-follow-") as directory:
    db = Path(directory) / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        peer.execute("""INSERT INTO flows_consensus_leases
            (run_id, owner_host_id, owner_pid, owner_nonce, granted_at_ms, heartbeat_at_ms)
            VALUES (?, ?, ?, ?, 10, 10)""", (run, *owner.values()))
        for seq in (0, 2, 5):
            insert(peer, run, seq, json.dumps({"value": [seq, "雪\r\n"]}, ensure_ascii=False, indent=2),
                   '{\r\n"meta": true\r\n}')
        companion = "flows.companion/run-store/" + hashlib.sha256(run.encode()).hexdigest()
        insert(peer, companion, 0, '"companion"')
        peer.commit()

        for args in (("--snapshot",), ("--order", "desc"), ("--event-type", "fixture.seed")):
            result = command(db, "follow", args=args)
            assert result.returncode == 2 and not result.stdout and b"journal follow" in result.stderr, result
        for args in (("--limit", "0"), ("--after", "9007199254740991")):
            result = command(db, "follow", args=args)
            assert result.returncode == 1 and not result.stdout, result
            assert json.loads(result.stderr) == {"error": "invalid_event"}, result

        with follow(db, "--companion", "run-store") as (_, lines):
            row = entry(lines)
            assert row["runId"] == companion and row["payload"] == "companion"
            quiet(lines, 0.15)

        with follow(db, "--limit", "1") as (proc, lines):
            past = [entry(lines) for _ in range(3)]
            assert [row["seq"] for row in past] == [0, 2, 5]
            assert [row["payload"] for row in past] == [{"value": [seq, "雪\r\n"]} for seq in (0, 2, 5)]
            assert all(row["meta"] == {"meta": True} for row in past)
            insert(peer, run, 6, '"uncommitted"')
            quiet(lines)
            peer.rollback()
            assert append(db, "committed by another process") == 6
            row = entry(lines)
            assert row["seq"] == 6 and row["payload"] == "committed by another process"
            proc.send_signal(signal.SIGSTOP)
            assert append(db, "unread") == 7 and append(db, "retained") == 8
            request(db, "save-checkpoint", {"seq": 8, "state": {"secret": "state-is-not-a-journal-entry"}})
            result = request(db, "compact", {"upTo": 8})
            assert result["checkpointSeq"] == 8 and result["deleted"] == 5
            proc.send_signal(signal.SIGCONT)
            compacted(proc, lines, 8)

        result = command(db, "follow", args=("--after", "6"))
        assert result.returncode == 1 and not result.stdout
        assert json.loads(result.stderr) == {"error": "compacted", "checkpointSeq": 8}
        with follow(db, "--after", "7") as (_, lines):
            row = entry(lines)
            assert row["seq"] == 8 and row["payload"] == "retained"

        with follow(db, "--after", "8") as (_, lines):
            quiet(lines, 0.15)
            assert append(db, "after reconnect") == 9
            row = entry(lines)
            assert row["seq"] == 9 and row["payload"] == "after reconnect"

        # Three valid entries exceed the existing 32 MiB page budget when
        # collected together. The follower retries a narrower page from the
        # unchanged cursor and delivers each entry once.
        large = "follow-page-byte-limit"
        size = 11 * 1024 * 1024
        encoded = json.dumps("a" * size)
        for seq in range(3):
            insert(peer, large, seq, encoded)
        peer.commit()
        oversized = command(db, "entries", run_id=large)
        assert oversized.returncode == 1 and not oversized.stdout
        assert json.loads(oversized.stderr) == {"error": "page_byte_limit"}
        with follow(db, "--limit", "3", run_id=large) as (proc, lines):
            for seq in range(3):
                row = entry(lines)
                assert row["seq"] == seq and len(row["payload"]) == size and row["payload"].count("a") == size
            insert(peer, large, 3, 'invalid-json')
            peer.commit()
            assert lines.get(timeout=10) is None and proc.wait(timeout=10) == 1
            assert json.loads(proc.stderr.read()) == {"error": "decode_failed"}

print("Journal following replayed sparse history, observed peer commits, reported compaction, and re-paged large entries.")
