"""Signal the same event wait from different processes and read the durable winner."""

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
flow = "Await-雪🚀"
name = "WaitFor/review"


def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def token(run, *, addressed_flow=flow, addressed_name=name):
    return base64.urlsafe_b64encode(packed([addressed_flow, run, addressed_name]).encode()).decode().rstrip("=")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def command(db, action, body, error=None):
    result = subprocess.run([binary, "deferred", action, "--state", db, "--json"],
                            input=packed(body).encode(), capture_output=True, timeout=18)
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr)["error"] == error, result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-deferred-") as tmp:
    filename = Path(tmp).resolve() / "state.sqlite"
    with sqlite3.connect(filename) as db:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            db.executescript((fixtures / fixture).read_text())
        db.executemany("""INSERT INTO flows_runs
            (run_id, status, created_at_ms, state_json, waiting_reason, waiting_token, cancel_requested_at_ms)
            VALUES (?, 'suspended', 1, ?, ?, ?, ?)""", [
                (run, packed({"flowName": flow}), reason, token(run), cancelled)
                for run, reason, cancelled in [("race", "event", None), ("receipt", "event", None),
                                               ("approval", "approval", None), ("cancelled", "event", 0)]
            ])
        db.execute("""CREATE TRIGGER refuse_deferred BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'receipt' AND NEW.event_type = 'flows.engine.deferred-completed'
            BEGIN SELECT RAISE(ABORT, 'simulated journal write loss'); END""")

    assert command(filename, "get", {"token": token("race")}) is None
    command(filename, "get", {"token": "bad token"}, "token_invalid")
    command(filename, "signal", {"token": token("race")}, "invalid_input")
    command(filename, "signal", {"token": token("race"), "value": "x" * (256 * 1024)}, "invalid_input")
    for bad in (token("missing"), token("approval"), token("cancelled"), token("race", addressed_flow="other"),
                token("race", addressed_name="WaitFor/another")):
        assert command(filename, "signal", {"token": bad, "value": 1}) == {"_tag": "NotWaiting"}

    request = {"token": token("receipt"), "value": None, "metadata": None}
    command(filename, "signal", request, "persistence_failed")
    assert command(filename, "get", {"token": token("receipt")}) is None
    with sqlite3.connect(filename) as db:
        assert db.execute("SELECT count(*) FROM flows_journal_events").fetchone() == (0,)
        db.execute("DROP TRIGGER refuse_deferred")
    receipt = command(filename, "signal", request)
    assert receipt["_tag"] == "Completed"
    assert receipt["completion"]["exit"] == {"_id": "Exit", "_tag": "Success", "value": None}
    assert "metadata" in receipt["completion"] and receipt["completion"]["metadata"] is None

    def send(value):
        return command(filename, "signal", {"token": token("race"), "value": {"candidate": value, "input": "private"}})

    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(send, range(9)))
    assert [reply["_tag"] for reply in responses].count("Completed") == 1
    assert [reply["_tag"] for reply in responses].count("Existing") == 8
    winner = command(filename, "get", {"token": token("race")})
    assert all(reply["completion"] == winner for reply in responses)
    assert winner["exit"]["value"]["candidate"] in range(9) and "metadata" not in winner

    with sqlite3.connect(filename) as db:
        rows = db.execute("""SELECT source_id, source_seq, seq, event_type, payload_json, meta_json
             FROM flows_journal_events WHERE run_id = 'race'""").fetchall()
        assert len(rows) == 1
        source, source_seq, seq, kind, record, meta = rows[0]
        assert (source, source_seq, seq, kind) == (
            "blood.deferred:" + digest(packed([flow, "race", name])), 0, 0, "flows.engine.deferred-completed")
        exit_text, at, consumed = db.execute("""SELECT exit_json, completed_at_ms, consumed_at_ms
            FROM flows_deferred_completions WHERE execution_id = 'race'""").fetchone()
        assert json.loads(record) == {"flowName": flow, "executionId": "race", "deferredName": name,
                                      "completedAtMs": at, "exitDigest": digest(exit_text), "metadataDigest": None}
        assert json.loads(meta) == {"lineageId": 'smithers-journal-lineage/v1:["race"]'}
        assert "private" not in record and consumed is None
        db.execute("UPDATE flows_runs SET waiting_token = 'different' WHERE run_id = 'race'")
    assert send(99) == {"_tag": "NotWaiting"}
    assert command(filename, "get", {"token": token("race")}) == winner

print("Deferred delivery passed exact event matching, concurrent first-writer replay, a journal failure rollback, and redacted receipts.")
