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


def invoke(db, run_id):
    return subprocess.run(
        [binary, "runs", "cancel", run_id, "--state", db, "--json"],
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
        for terminal in ("completed", "failed", "cancelled"):
            peer.execute("UPDATE flows_runs SET status = ?, cancel_requested_at_ms = 17 WHERE run_id = ?", (terminal, terminal))
        peer.commit()

        before = revision(peer)
        assert reply(invoke(db, "missing")) == {"_tag": "NotFound"}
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

        peer.execute("DROP TRIGGER flows_runs_revision_update")
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'broken'").fetchone() == (None,)
        before = revision(peer)
        rejected = invoke(db, "broken")
        assert rejected.returncode == 1 and not rejected.stdout, rejected
        assert rejected.stderr == b"RunStoreError: persistence_failed (schema)\n", rejected
        assert revision(peer) == before
        assert peer.execute("SELECT cancel_requested_at_ms FROM flows_runs WHERE run_id = 'broken'").fetchone() == (None,)

print("Cancellation passed native status, idempotence, revision, competing request, and rollback fixtures.")
