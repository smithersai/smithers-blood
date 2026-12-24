"""Verify atomic fresh attempt admission against the pinned SQLite layout."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
run = "run-admission-🚀"
owner = {"hostId": "admitter-雪", "pid": 19, "nonce": "admission"}
request = {"owner": owner, "sourceId": "fixture-admission-雪", "lineageId": "test-lineage", "tier": "compensable"}


def call(family, verb, run_id, *, args=(), body=None, error=None):
    result = subprocess.run([binary, family, verb, run_id, "--state", database, "--json", *args],
                            input=json.dumps(body).encode() if body is not None else b"", capture_output=True, timeout=20)
    if error:
        assert result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == error, result
        return json.loads(result.stderr)
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def admit(step, *, attempt=1, body=request, run_id=run, error=None):
    return call("attempts", "admit", run_id, args=("--step", step, "--attempt", str(attempt)), body=body, error=error)


def settle(step, *, attempt=1, admission=request, error=None, **fields):
    return call("attempts", "settle", run, args=("--step", step, "--attempt", str(attempt)),
                body={"admission": admission, **fields}, error=error)


def digest(text):
    return sha256(text.encode()).hexdigest()


with tempfile.TemporaryDirectory(prefix="smithers-attempt-admission-") as directory:
    database = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(database)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        step = digest("step-雪")
        assert admit(step, run_id="missing") == {"_tag": "RunNotFound"}
        call("runs", "create", run, body={})
        assert admit(step) == {"_tag": "FenceLost"}
        assert call("runs", "claim-and-own", run, body={
            "owner": owner, "expected": {"status": "pending", "owner": None, "heartbeatAtMs": None}, "nowMs": 10,
        }) == {"_tag": "Activated"}
        assert admit(step, body={**request, "owner": {**owner, "nonce": "foreign"}}) == {"_tag": "FenceLost"}
        peer.execute("UPDATE flows_consensus_leases SET owner_nonce = 'drift' WHERE run_id = ?", (run,))
        peer.commit()
        assert admit(step) == {"_tag": "FenceLost"}
        peer.execute("UPDATE flows_consensus_leases SET owner_nonce = ? WHERE run_id = ?", (owner["nonce"], run))
        peer.commit()
        assert admit(step, attempt=2, body={**request, "tier": "irreversible"}) == {
            "_tag": "IrreversibleRetryRequiresIdempotencyKey",
        }
        admit(step.upper(), error="invalid_attempt")
        admit(step, attempt=0, error="invalid_attempt")
        admit(step, body={**request, "tier": "sealed"}, error="invalid_attempt")
        assert peer.execute("SELECT count(*) FROM flows_attempts").fetchone() == (0,)

        peer.execute("BEGIN IMMEDIATE")
        deadline = time.time_ns() // 1_000_000 + 350
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(admit, step, body={**request, "latestStartMs": deadline})
            while time.time_ns() // 1_000_000 <= deadline:
                time.sleep(0.01)
            peer.rollback()
            assert pending.result() == {"_tag": "RetryExpired"}
        assert peer.execute("SELECT count(*) FROM flows_attempts").fetchone() == (0,)

        peer.execute("BEGIN")
        assert peer.execute("SELECT count(*) FROM flows_attempts").fetchone() == (0,)
        with ThreadPoolExecutor(max_workers=8) as pool:
            replies = list(pool.map(lambda _: admit(step), range(16)))
        assert replies.count({"_tag": "Started", "seq": 0}) == 1
        assert replies.count({"_tag": "AlreadyRecorded"}) == 15
        assert peer.execute("SELECT count(*) FROM flows_attempts").fetchone() == (0,)
        assert peer.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = ?", (run,)).fetchone() == (0,)
        peer.rollback()
        row = call("attempts", "get", run, args=("--step", step, "--attempt", "1"))["attempt"]
        assert row["state"] == "running" and row["meta"] == {"tier": "compensable", "admittedBy": owner}
        stored = peer.execute("""
            SELECT source_id, source_seq, event_type, payload_json, meta_json, emitted_at_ms
            FROM flows_journal_events WHERE run_id = ? AND seq = 0
        """, (run,)).fetchone()
        assert stored[:3] == (f'{request["sourceId"]}:attempt:{step}:1:started', 0, "flows.engine.attempt-started")
        assert json.loads(stored[3]) == {"runId": run, "stepKeyDigest": step, "attempt": 1, "tier": "compensable"}
        assert json.loads(stored[4]) == {"lineageId": request["lineageId"]}
        assert stored[5] == row["startedAtMs"]

        rejected = digest("journal-reject")
        peer.executescript("""
            CREATE TRIGGER refuse_attempt_start BEFORE INSERT ON flows_journal_events
            WHEN NEW.event_type = 'flows.engine.attempt-started'
            BEGIN SELECT RAISE(ABORT, 'fixture rejects the journal entry'); END;
        """)
        failure = admit(rejected, error="persistence_failed")
        assert failure["stage"] == "journal" and failure["sqliteCode"] & 255 == 19
        assert peer.execute("SELECT count(*) FROM flows_attempts WHERE step_key_digest = ?", (rejected,)).fetchone() == (0,)
        peer.execute("DROP TRIGGER refuse_attempt_start")
        peer.commit()
        assert admit(rejected, attempt=2, body={**request, "tier": "irreversible", "keyed": True}) == {"_tag": "Started", "seq": 1}

        duplicate = digest("existing-journal-receipt")
        call("journal", "append", run, body={"owner": owner, "event": {
            "sourceId": f'{request["sourceId"]}:attempt:{duplicate}:1:started', "sourceSeq": 0,
            "eventType": "flows.engine.attempt-started", "payload": {
                "runId": run, "stepKeyDigest": duplicate, "attempt": 1, "tier": "compensable",
            }, "meta": {"lineageId": request["lineageId"]},
        }})
        conflict = admit(duplicate, error="persistence_failed")
        assert conflict["stage"] == "journal"
        assert peer.execute("SELECT count(*) FROM flows_attempts WHERE step_key_digest = ?", (duplicate,)).fetchone() == (0,)
        assert peer.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = ?", (run,)).fetchone() == (3,)

        assert settle(digest("missing"), outcome=None) == {"_tag": "NotFound"}
        assert settle(step, admission={**request, "owner": {**owner, "nonce": "foreign"}}, outcome=None) == {"_tag": "FenceLost"}
        settle(step, error="invalid_attempt")
        settle(step, admission={**request, "lineageId": "wrong-lineage"}, outcome=None, error="persistence_failed")
        peer.executescript("""
            CREATE TRIGGER refuse_attempt_finish BEFORE INSERT ON flows_journal_events
            WHEN NEW.event_type = 'flows.engine.attempt-finished'
            BEGIN SELECT RAISE(ABORT, 'fixture rejects the completion entry'); END;
        """)
        failure = settle(step, outcome=None, error="persistence_failed")
        assert failure["stage"] == "journal" and failure["sqliteCode"] & 255 == 19
        assert call("attempts", "get", run, args=("--step", step, "--attempt", "1"))["attempt"] == row
        peer.execute("DROP TRIGGER refuse_attempt_finish")
        peer.commit()
        peer.execute("BEGIN")
        assert peer.execute("SELECT state FROM flows_attempts WHERE step_key_digest = ?", (step,)).fetchone() == ("running",)
        with ThreadPoolExecutor(max_workers=8) as pool:
            finishes = list(pool.map(lambda _: settle(step, outcome=None), range(16)))
        assert finishes.count({"_tag": "Settled", "seq": 3}) == 1
        assert finishes.count({"_tag": "StateChanged"}) == 15
        assert peer.execute("SELECT state FROM flows_attempts WHERE step_key_digest = ?", (step,)).fetchone() == ("running",)
        assert peer.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = ?", (run,)).fetchone() == (3,)
        peer.rollback()
        terminal = call("attempts", "get", run, args=("--step", step, "--attempt", "1"))["attempt"]
        assert terminal["state"] == "succeeded" and terminal["outcome"] is None and "error" not in terminal
        fact = peer.execute("SELECT source_id, payload_json, emitted_at_ms FROM flows_journal_events WHERE run_id = ? AND seq = 3",
                            (run,)).fetchone()
        assert fact[0] == f'{request["sourceId"]}:attempt:{step}:1:finished'
        assert json.loads(fact[1]) == {"runId": run, "stepKeyDigest": step, "attempt": 1, "state": "succeeded"}
        assert fact[2] == terminal["finishedAtMs"]

        call("journal", "save-checkpoint", run, body={"owner": owner, "seq": 2, "state": {}})
        assert call("journal", "compact", run, body={"owner": owner, "upTo": 2})["deleted"] == 2
        action_error = {"_tag": "FixtureFailure", "reason": "typed"}
        failed = call("attempts", "settle", run, args=("--step", rejected, "--attempt", "2"), body={
            "admission": {**request, "tier": "irreversible", "keyed": True}, "error": action_error,
        })
        assert failed == {"_tag": "Settled", "seq": 4}
        failed_row = call("attempts", "get", run, args=("--step", rejected, "--attempt", "2"))["attempt"]
        assert failed_row["state"] == "failed" and "outcome" not in failed_row
        assert failed_row["error"] == {"reasons": [{"_tag": "Fail", "error": action_error}]}

        crossing = digest("retained-crossing")
        assert admit(crossing) == {"_tag": "Started", "seq": 5}
        call("attempts", "patch", run, args=("--step", crossing, "--attempt", "1"), body={
            "owner": owner, "patch": {"outcome": {"crossing": "retained"}},
        })
        assert settle(crossing, outcome={"crossing": "overwritten"}) == {"_tag": "StateChanged"}
        unadopted = digest("unadopted")
        assert admit(unadopted) == {"_tag": "Started", "seq": 6}
        successor = {"hostId": "next", "pid": 24, "nonce": "successor"}
        assert call("runs", "claim-and-own", run, body={
            "owner": successor, "nowMs": 40050, "expected": {"status": "running", "owner": owner, "heartbeatAtMs": 10},
            "evidence": {"kind": "lease-expired", "expectedOwner": owner, "checkedAtMs": 40050},
        }) == {"_tag": "Activated"}
        assert settle(unadopted, admission={**request, "owner": successor}, outcome=None) == {"_tag": "FenceLost"}

        guarded = digest("cancel-before-commit")
        carried = {**request, "owner": successor}
        assert admit(guarded, body=carried)["_tag"] == "Started"
        peer.execute("BEGIN IMMEDIATE")
        peer.execute("UPDATE flows_runs SET cancel_requested_at_ms = 0 WHERE run_id = ?", (run,))
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(settle, guarded, admission=carried, outcome=None, requireNoCancellation=True)
            time.sleep(0.15)
            peer.commit()
            assert pending.result() == {"_tag": "CancelRequested"}
        guarded_row = call("attempts", "get", run, args=("--step", guarded, "--attempt", "1"))["attempt"]
        assert guarded_row["state"] == "running" and "outcome" not in guarded_row
        assert settle(guarded, admission=carried, outcome=None)["_tag"] == "Settled"

        tracked = {**carried, "tier": "irreversible", "effectKind": "publish-fixture"}
        record = digest("tracked-boundary")
        for bad in (
            {**tracked, "tier": "compensable"},
            {**tracked, "keyed": True},
            {**tracked, "effectKind": "flows/engine-store/child-spawn"},
            {**tracked, "effectKind": ""},
            {**tracked, "sourceId": "a" * 1024},
        ):
            admit(record, body=bad, error="invalid_attempt")
        assert peer.execute("SELECT count(*) FROM flows_attempts WHERE step_key_digest = ?", (record,)).fetchone() == (0,)
        started = admit(record, body=tracked)
        assert started["_tag"] == "Started"
        settle(record, admission={**tracked, "effectKind": "wrong-fixture"}, outcome=None, error="invalid_attempt")
        settle(record, admission={**tracked, "sourceId": "different-fixture"}, outcome=None, error="persistence_failed")
        # Compact away the content of the intent. Exact archival receipts still authorize settlement.
        fence = started["seq"] + 1
        call("journal", "append", run, body={"owner": successor, "event": {
            "sourceId": "archive-tracked-fixture", "sourceSeq": 0, "eventType": "fixture.archive", "payload": None,
        }})
        call("journal", "save-checkpoint", run, body={"owner": successor, "seq": fence + 1, "state": {}})
        call("journal", "compact", run, body={"owner": successor, "upTo": fence + 1})
        assert peer.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = ? AND seq = ?",
                            (run, fence)).fetchone() == (0,)
        assert settle(record, admission=tracked, outcome={"apiKey": "synthetic", "public": None})["_tag"] == "Settled"
        terminal = peer.execute("SELECT payload_json FROM flows_journal_events WHERE run_id = ? AND source_id = ?",
                                (run, f'{tracked["sourceId"]}:effect:{run}:{record}:1:succeeded')).fetchone()
        assert json.loads(terminal[0])["effect"]["output"] == {"apiKey": "[REDACTED]", "public": None}
        assert settle(record, admission=tracked, outcome=None) == {"_tag": "StateChanged"}

        previous = digest("tracked-earlier-terminal")
        assert admit(previous, body=tracked)["_tag"] == "Started"
        identity = f"{run}:{previous}:1"
        event = {"sourceId": f'{tracked["sourceId"]}:effect:{identity}:unknown', "sourceSeq": 0,
                 "eventType": "flows.time-travel.effect-boundary", "payload": {}, "meta": {}}
        call("journal", "append", run, body={"owner": successor, "event": event})
        settle(previous, admission=tracked, outcome=None, error="persistence_failed")
        assert peer.execute("SELECT state FROM flows_attempts WHERE step_key_digest = ?", (previous,)).fetchone() == ("running",)

print("Attempt admission and settlement passed ownership, cancellation races, WAL, archived receipts, and rollback checks.")
