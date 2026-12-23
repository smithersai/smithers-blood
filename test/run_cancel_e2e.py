"""Run cancellation requests through the installed CLI and native SQLite."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")


def invoke(db, run_id, *options):
    return subprocess.run(
        [binary, "runs", "cancel", run_id, "--state", db, "--json", *options],
        capture_output=True, timeout=8,
    )


def reply(proc):
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def revision(db):
    return db.execute("SELECT revision FROM flows_run_source WHERE singleton = 1").fetchone()[0]


with tempfile.TemporaryDirectory(prefix="smithers-blood-cancel-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for name in ("run_store_v1001.sql", "run_store_v1003.sql"):
            peer.executescript((fixtures / name).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        for run_id in ("pending", "running", "suspended", "completed", "failed", "cancelled", "race", "broken"):
            peer.execute("INSERT INTO flows_runs (run_id, status, created_at_ms, state_json) VALUES (?, 'pending', 1, '{}')", (run_id,))
        peer.execute("""UPDATE flows_runs SET status = 'running', owner_host_id = 'host',
                     owner_pid = 3, owner_nonce = 'owner', heartbeat_at_ms = 7 WHERE run_id = 'running'""")
        peer.execute("UPDATE flows_runs SET status = 'suspended' WHERE run_id = 'suspended'")
        peer.execute("INSERT INTO flows_runs (run_id, status, created_at_ms, cancel_requested_at_ms, state_json) VALUES ('zero-time', 'pending', 0, 0, '{}')")
        for terminal in ("completed", "failed", "cancelled"):
            peer.execute("UPDATE flows_runs SET status = ?, cancel_requested_at_ms = 17 WHERE run_id = ?", (terminal, terminal))
        peer.commit()

        before = revision(peer)
        assert reply(invoke(db, "missing")) == {"_tag": "NotFound"}
        assert reply(invoke(db, "zero-time")) == {"_tag": "AlreadyRequested", "requestedAtMs": 0}
        for terminal in ("completed", "failed", "cancelled"):
            assert reply(invoke(db, terminal)) == {"_tag": "Terminal", "status": terminal}
        assert revision(peer) == before

        for status in ("pending", "running", "suspended"):
            before = revision(peer)
            requested = reply(invoke(db, status))
            assert requested.pop("_tag") == "CancelRequested"
            assert set(requested) == {"requestedAtMs"} and requested["requestedAtMs"] > 0
            assert reply(invoke(db, status)) == {"_tag": "AlreadyRequested", **requested}
            assert revision(peer) == before + 1
            assert peer.execute("SELECT status, cancel_requested_at_ms FROM flows_runs WHERE run_id = ?", (status,)).fetchone() == (
                status, requested["requestedAtMs"],
            )
        assert peer.execute("SELECT owner_nonce, heartbeat_at_ms FROM flows_runs WHERE run_id = 'running'").fetchone() == ("owner", 7)

        before = revision(peer)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: reply(invoke(db, "race")), range(2)))
        assert {r["_tag"] for r in responses} == {"CancelRequested", "AlreadyRequested"}
        assert responses[0]["requestedAtMs"] == responses[1]["requestedAtMs"]
        assert revision(peer) == before + 1

        # Resolve membership from any round. Prior requests and settled rounds
        # retain their metadata, and a different lineage remains untouched.
        peer.executemany("""INSERT INTO flows_runs
            (run_id, status, created_at_ms, cancel_requested_at_ms, lineage_id, round_ordinal, state_json)
            VALUES (?, ?, 1, ?, ?, ?, '{}')""", [
                ("line-root", "completed", None, None, None),
                ("line-1", "pending", 8, "line-root", 1),
                ("line-2", "pending", None, "line-root", 2),
                ("line-3", "suspended", None, "line-root", 3),
                ("line-4", "failed", 9, "line-root", 4),
                ("line-5", "pending", None, "line-root", 5),
                ("unrelated", "pending", None, None, None),
                ("line-race-root", "pending", None, None, None),
                ("line-race-round", "pending", None, "line-race-root", 1),
                ("mixed-race-root", "pending", None, None, None),
                ("mixed-race-round", "pending", None, "mixed-race-root", 1),
                ("failed-root", "pending", None, None, None),
                ("failed-round", "pending", None, "failed-root", 1),
            ])
        peer.execute("""UPDATE flows_runs SET status = 'running', owner_host_id = 'host', owner_pid = 3,
            owner_nonce = 'lineage-owner', heartbeat_at_ms = 10 WHERE run_id = 'line-5'""")
        peer.execute("""UPDATE flows_runs SET claim_host_id = 'host', claim_pid = 4, claim_nonce = 'lineage-claim',
            claimed_at_ms = 11 WHERE run_id = 'line-2'""")
        peer.commit()
        before = revision(peer)
        assert reply(invoke(db, "missing", "--lineage")) == {"_tag": "NotFound"}
        response = reply(invoke(db, "line-1", "--lineage"))
        assert response["_tag"] == "CancelRequested"
        request = response["requestedAtMs"]
        assert revision(peer) == before + 3
        assert peer.execute("""SELECT run_id, cancel_requested_at_ms FROM flows_runs
            WHERE (run_id LIKE 'line-%' AND run_id NOT LIKE 'line-race-%') OR run_id = 'unrelated' ORDER BY run_id""").fetchall() == [
                ("line-1", 8), ("line-2", request), ("line-3", request), ("line-4", 9),
                ("line-5", request), ("line-root", None), ("unrelated", None),
            ]
        assert peer.execute("SELECT owner_nonce, heartbeat_at_ms FROM flows_runs WHERE run_id = 'line-5'").fetchone() == ("lineage-owner", 10)
        assert peer.execute("SELECT claim_nonce, claimed_at_ms FROM flows_runs WHERE run_id = 'line-2'").fetchone() == ("lineage-claim", 11)
        assert reply(invoke(db, "line-root", "--lineage")) == {"_tag": "AlreadyRequested", "requestedAtMs": request}
        peer.execute("""UPDATE flows_runs SET status = 'completed', owner_host_id = NULL, owner_pid = NULL,
            owner_nonce = NULL, heartbeat_at_ms = NULL WHERE run_id IN ('line-1', 'line-2', 'line-3', 'line-5')""")
        peer.commit()
        assert reply(invoke(db, "line-2", "--lineage")) == {"_tag": "Terminal", "status": "completed"}

        before = revision(peer)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(
                lambda run_id: reply(invoke(db, run_id, "--lineage")),
                ("line-race-root", "line-race-round"),
            ))
        assert {r["_tag"] for r in responses} == {"CancelRequested", "AlreadyRequested"}
        assert responses[0]["requestedAtMs"] == responses[1]["requestedAtMs"]
        assert revision(peer) == before + 2

        before = revision(peer)
        with ThreadPoolExecutor(max_workers=2) as pool:
            single = pool.submit(invoke, db, "mixed-race-round")
            batch = pool.submit(invoke, db, "mixed-race-root", "--lineage")
            single_response = reply(single.result())
            batch_response = reply(batch.result())
        assert single_response["_tag"] in {"CancelRequested", "AlreadyRequested"}
        assert batch_response["_tag"] == "CancelRequested"
        assert revision(peer) == before + 2
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'mixed-race-round'").fetchone() == (
            single_response["requestedAtMs"],
        )
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'mixed-race-root'").fetchone() == (
            batch_response["requestedAtMs"],
        )

        before = revision(peer)
        peer.execute("BEGIN IMMEDIATE")
        try:
            busy = invoke(db, "unrelated", "--lineage")
            assert busy.returncode == 1 and not busy.stdout, busy
            assert busy.stderr == b"RunStoreError: persistence_failed (step, SQLite 5)\n", busy
        finally:
            peer.rollback()
        assert revision(peer) == before
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'unrelated'").fetchone() == (None,)

        peer.execute("DROP TRIGGER flows_runs_revision_update")
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'broken'").fetchone() == (None,)
        before = revision(peer)
        rejected = invoke(db, "broken")
        assert rejected.returncode == 1 and not rejected.stdout, rejected
        assert rejected.stderr == b"RunStoreError: persistence_failed (schema)\n", rejected
        assert revision(peer) == before
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'broken'").fetchone() == (None,)
        no_revision = invoke(db, "failed-root", "--lineage")
        assert no_revision.returncode == 1 and not no_revision.stdout, no_revision
        assert no_revision.stderr == b"RunStoreError: persistence_failed (schema)\n", no_revision
        assert revision(peer) == before
        peer.executescript("""
            CREATE TRIGGER selective_update AFTER UPDATE ON flows_runs WHEN NEW.run_id = 'failed-root' BEGIN
                UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
                UPDATE flows_run_changes SET revision = (SELECT revision FROM flows_run_source) WHERE run_id = NEW.run_id;
            END;
        """)
        rejected_lineage = invoke(db, "failed-round", "--lineage")
        assert rejected_lineage.returncode == 1 and not rejected_lineage.stdout, rejected_lineage
        assert rejected_lineage.stderr == b"RunStoreError: persistence_failed (schema)\n", rejected_lineage
        assert revision(peer) == before
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id LIKE 'failed-%'").fetchall() == [(None,), (None,)]
        peer.executescript("""
            CREATE TRIGGER unmarked_head AFTER UPDATE ON flows_runs WHEN NEW.run_id = 'unrelated' BEGIN
                UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
                UPDATE flows_run_changes SET revision = (SELECT revision FROM flows_run_source) WHERE run_id = NEW.run_id;
                UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
            END;
        """)
        rejected_head = invoke(db, "unrelated", "--lineage")
        assert rejected_head.returncode == 1 and not rejected_head.stdout, rejected_head
        assert rejected_head.stderr == b"RunStoreError: persistence_failed (schema)\n", rejected_head
        assert revision(peer) == before
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'unrelated'").fetchone() == (None,)

print("Cancellation passed native status, idempotence, lineage selection, revision, contention, and rollback fixtures.")
