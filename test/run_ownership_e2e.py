"""Test native renewal and cancellation acknowledgement against the pinned schema."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
owner = {"hostId": "host-local", "pid": 23, "nonce": "incarnation-one"}
seed = 22983


def run(db, verb, run_id, now=0, identity=owner, error=None):
    input_bytes = json.dumps({"owner": identity, **({"nowMs": now} if now is not None else {})}).encode()
    proc = subprocess.run(
        [binary, "runs", verb, run_id, "--state", db, "--json"],
        input=input_bytes, capture_output=True, timeout=8,
    )
    assert b"incarnation-one" not in proc.stdout + proc.stderr, proc
    if error:
        assert proc.returncode == 1 and not proc.stdout and proc.stderr.startswith(error), proc
        return None
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def insert(db, run_id, stamp, claim=False):
    db.execute("""INSERT INTO flows_runs
        (run_id, status, created_at_ms, owner_host_id, owner_pid, owner_nonce, heartbeat_at_ms, state_json)
        VALUES (?, 'running', 0, ?, ?, ?, ?, '{}')""", (run_id, *owner.values(), stamp))
    db.execute("""INSERT INTO flows_consensus_leases
        (run_id, owner_host_id, owner_pid, owner_nonce, granted_at_ms, heartbeat_at_ms)
        VALUES (?, ?, ?, ?, 0, ?)""", (run_id, *owner.values(), stamp))
    if claim:
        for table in ("flows_runs", "flows_consensus_leases"):
            db.execute(f"""UPDATE {table} SET claim_host_id = 'peer', claim_pid = 5,
                claim_nonce = 'claim', claimed_at_ms = 4 WHERE run_id = ?""", (run_id,))


def timestamps(db, run_id):
    return db.execute("""SELECT r.heartbeat_at_ms, l.heartbeat_at_ms FROM flows_runs r
        JOIN flows_consensus_leases l USING(run_id) WHERE run_id = ?""", (run_id,)).fetchone()


def revision(db):
    return db.execute("SELECT revision FROM flows_run_source WHERE singleton = 1").fetchone()[0]


with tempfile.TemporaryDirectory(prefix="smithers-ownership-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for file in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql"):
            peer.executescript((fixtures / file).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        insert(peer, "ordinary", 100)
        insert(peer, "reserved", 120, claim=True)
        insert(peer, "race", 0)
        insert(peer, "broken", 77)
        insert(peer, "default-clock", 3)
        insert(peer, "orphan", 9)
        peer.commit()

        before = revision(peer)
        assert run(db, "heartbeat", "missing") == {"_tag": "NotFound"}
        for field, wrong in (("hostId", "another-host"), ("pid", 999), ("nonce", "another-incarnation")):
            impostor = {**owner, field: wrong}
            assert run(db, "heartbeat", "ordinary", 400, impostor) == {"_tag": "FenceLost"}
            assert run(db, "acknowledge-cancel", "ordinary", 400, impostor) == {"acknowledged": False}
        assert run(db, "acknowledge-cancel", "ordinary", 400) == {"acknowledged": False}
        assert run(db, "reconfirm", "reserved", 400) == {"_tag": "FenceLost"}
        assert timestamps(peer, "reserved") == (120, 120)
        assert revision(peer) == before

        invalid = b"RunStoreError: invalid_run"
        run(db, "heartbeat", "ordinary", int(time.time() * 1000) + 60000, error=invalid)
        run(db, "heartbeat", "ordinary", -1, error=invalid)
        run(db, "heartbeat", "ordinary", 0, {**owner, "pid": 9007199254740992}, error=invalid)
        run(db, "heartbeat", "ordinary", 0, {**owner, "nonce": "\0"}, error=invalid)
        run(db, "heartbeat", "ordinary", 0, {**owner, "nonce": "\ud800"}, error=invalid)
        assert revision(peer) == before

        assert run(db, "heartbeat", "reserved", 401) == {"_tag": "Updated"}
        assert timestamps(peer, "reserved") == (401, 401)
        assert peer.execute("SELECT claim_nonce FROM flows_consensus_leases WHERE run_id = 'reserved'").fetchone() == ("claim",)
        assert run(db, "reconfirm", "ordinary", 200) == {"_tag": "Updated"}
        assert run(db, "heartbeat", "ordinary", 150) == {"_tag": "Updated"}
        assert timestamps(peer, "ordinary") == (200, 200)

        rng = random.Random(seed)
        for index in range(96):
            run_id = f"generated-{index}"
            previous = rng.randrange(10000)
            reading = rng.randrange(10000)
            has_claim = rng.choice((True, False))
            verb = rng.choice(("heartbeat", "reconfirm"))
            insert(peer, run_id, previous, claim=has_claim)
            peer.commit()
            blocked = has_claim and verb == "reconfirm"
            assert run(db, verb, run_id, reading) == {"_tag": "FenceLost" if blocked else "Updated"}
            expected = previous if blocked else max(previous, reading)
            assert timestamps(peer, run_id) == (expected, expected)

        with ThreadPoolExecutor(max_workers=4) as pool:
            pulses = [12, 100, 3, 220, 11, 211, 22, 39]
            assert all(result == {"_tag": "Updated"} for result in pool.map(lambda n: run(db, "heartbeat", "race", n), pulses))
        assert timestamps(peer, "race") == (220, 220)

        # Record intent on the run row, then let only the incumbent owner
        # acknowledge it. A second acknowledgement keeps the first receipt.
        peer.execute("UPDATE flows_runs SET cancel_requested_at_ms = 8 WHERE run_id = 'ordinary'")
        peer.commit()
        assert run(db, "acknowledge-cancel", "ordinary", 99, {**owner, "nonce": "alt"}) == {"acknowledged": False}
        assert run(db, "acknowledge-cancel", "ordinary", 0) == {"acknowledged": True}
        assert run(db, "acknowledge-cancel", "ordinary", 10) == {"acknowledged": True}
        raw, state = peer.execute("SELECT cancel_acknowledgement_json, status FROM flows_runs WHERE run_id = 'ordinary'").fetchone()
        assert json.loads(raw) == {"observedAtMs": 0, "owner": owner}
        assert state == "running" and timestamps(peer, "ordinary") == (200, 200)

        begin = int(time.time() * 1000)
        assert run(db, "heartbeat", "default-clock", None) == {"_tag": "Updated"}
        pulse, lease = timestamps(peer, "default-clock")
        assert begin <= pulse == lease <= int(time.time() * 1000)
        peer.execute("UPDATE flows_runs SET cancel_requested_at_ms = 8 WHERE run_id = 'default-clock'")
        peer.commit()
        assert run(db, "acknowledge-cancel", "default-clock", None) == {"acknowledged": True}
        receipt, = peer.execute("SELECT cancel_acknowledgement_json FROM flows_runs WHERE run_id = 'default-clock'").fetchone()
        assert pulse <= json.loads(receipt)["observedAtMs"] <= int(time.time() * 1000)

        peer.execute("DELETE FROM flows_runs WHERE run_id = 'orphan'")
        peer.commit()
        before = revision(peer)
        assert run(db, "heartbeat", "orphan", 300) == {"_tag": "NotFound"}
        assert revision(peer) == before
        assert peer.execute("SELECT heartbeat_at_ms FROM flows_consensus_leases WHERE run_id = 'orphan'").fetchone() == (9,)

        # A run row with no matching database lease has lost its fence, even
        # while the row still displays the incumbent owner.
        peer.execute("DELETE FROM flows_consensus_leases WHERE run_id = 'race'")
        peer.commit()
        before = revision(peer)
        assert run(db, "heartbeat", "race", 300) == {"_tag": "FenceLost"}
        assert revision(peer) == before
        assert peer.execute("SELECT heartbeat_at_ms FROM flows_runs WHERE run_id = 'race'").fetchone() == (220,)

        peer.execute("UPDATE flows_runs SET heartbeat_at_ms = 900 WHERE run_id = 'broken'")
        peer.commit()
        before = revision(peer)
        run(db, "heartbeat", "broken", 201, error=b"RunStoreError: persistence_failed (schema)")
        assert revision(peer) == before and timestamps(peer, "broken") == (900, 77)
        peer.execute("UPDATE flows_runs SET heartbeat_at_ms = 77 WHERE run_id = 'broken'")
        peer.commit()
        before = revision(peer)

        # Both writes roll back if the revision feed fails publication.
        peer.execute("DROP TRIGGER flows_runs_revision_update")
        run(db, "heartbeat", "broken", 201, error=b"RunStoreError: persistence_failed (schema)")
        assert revision(peer) == before and timestamps(peer, "broken") == (77, 77)

print(f"Lease renewal and cancellation acknowledgement passed, including 96 generated cases (seed {seed}).")
