"""Exercise ownership admission, races and transaction rollback with a native database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
from random import Random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
pending = {"status": "pending", "owner": None, "heartbeatAtMs": None}
owner = {"hostId": "fixture-雪", "pid": 18, "nonce": "fixture-incarnation"}


def command(db, verb, run, body, error=None):
    result = subprocess.run(
        [binary, "runs", verb, run, "--state", db, "--json"], input=json.dumps(body).encode(),
        capture_output=True, timeout=15,
    )
    if error:
        assert result.returncode == 1 and not result.stdout and error in result.stderr.decode(), result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def events(peer, run):
    stream = "flows.companion/run-store/" + hashlib.sha256(run.encode()).hexdigest()
    return [(kind, json.loads(payload), json.loads(meta)) for kind, payload, meta in peer.execute(
        "SELECT event_type, payload_json, meta_json FROM flows_journal_events WHERE run_id = ? ORDER BY seq", (stream,)
    )]


def facts(run, kinds, who=owner):
    return [("flows.consensus." + kind, {"runId": run, "owner": who, "grantedAtMs": 51}, {"runId": run})
            for kind in kinds]


with tempfile.TemporaryDirectory(prefix="smithers-run-claim-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        for run in ("explicit-🚀", "stale", "abandon", "competing", "rollback", "missing-lease", "held-run"):
            command(db, "create", run, {})

        request = {"expected": pending, "claimant": owner, "nowMs": 51}
        activation = {"expected": pending, "claimant": owner, "claimedAtMs": 51}
        abandon = {"claimant": owner, "claimedAtMs": 51}
        command(db, "claim", "explicit-🚀", {**request, "expected": {"status": "pending"}}, error="invalid_run")
        assert command(db, "claim", "absent", request) == {"_tag": "NotFound"}
        assert command(db, "claim", "explicit-🚀", request) == {"_tag": "Claimed", "claimedAtMs": 51}
        assert command(db, "claim", "explicit-🚀", request) == {"_tag": "AlreadyClaimed"}
        assert command(db, "activate", "explicit-🚀", {**activation, "claimedAtMs": 52}) == {"_tag": "ClaimLost"}
        assert command(db, "activate", "explicit-🚀", activation) == {"_tag": "Activated"}
        assert command(db, "abandon-claim", "explicit-🚀", abandon) == {"_tag": "ClaimLost"}
        assert command(db, "claim", "explicit-🚀", request) == {"_tag": "HeartbeatFresh"}
        assert events(peer, "explicit-🚀") == facts("explicit-🚀", ["claimed", "activated"])
        live = peer.execute("""SELECT r.status, r.owner_host_id, r.owner_pid, r.owner_nonce, r.claim_host_id,
            r.started_at_ms, r.heartbeat_at_ms, l.heartbeat_at_ms, l.granted_at_ms, l.claim_host_id
            FROM flows_runs r JOIN flows_consensus_leases l USING (run_id) WHERE run_id = 'explicit-🚀'""").fetchone()
        assert live[:5] == ("running", *owner.values(), None)
        assert live[5] == live[6] == live[7] and live[8:] == (51, None)

        assert command(db, "claim", "stale", request)["_tag"] == "Claimed"
        peer.execute("UPDATE flows_runs SET status = 'suspended' WHERE run_id = 'stale'")
        peer.commit()
        assert command(db, "activate", "stale", activation) == {"_tag": "SnapshotChanged"}
        assert events(peer, "stale") == facts("stale", ["claimed", "released"])
        assert peer.execute("SELECT claim_host_id FROM flows_runs WHERE run_id = 'stale'").fetchone() == (None,)
        assert peer.execute("SELECT 1 FROM flows_consensus_leases WHERE run_id = 'stale'").fetchone() is None
        suspended = {**pending, "status": "suspended"}
        assert command(db, "claim", "stale", {**request, "expected": suspended})["_tag"] == "Claimed"
        assert command(db, "activate", "stale", {**activation, "expected": suspended})["_tag"] == "Activated"
        assert command(db, "transition-owned", "stale", {"owner": owner, "toStatus": "suspended"}) == {
            "_tag": "Transitioned",
        }
        assert peer.execute("SELECT owner_pid, finished_at_ms FROM flows_runs WHERE run_id = 'stale'").fetchone() == (None, None)
        assert command(db, "claim", "stale", {**request, "expected": suspended})["_tag"] == "Claimed"

        assert command(db, "claim", "abandon", request)["_tag"] == "Claimed"
        assert command(db, "abandon-claim", "abandon", {**abandon, "claimedAtMs": 50}) == {"_tag": "ClaimLost"}
        assert command(db, "abandon-claim", "abandon", abandon) == {"_tag": "Abandoned"}
        assert command(db, "abandon-claim", "abandon", abandon) == {"_tag": "ClaimLost"}
        assert events(peer, "abandon") == facts("abandon", ["claimed", "released"])
        assert peer.execute("SELECT 1 FROM flows_consensus_leases WHERE run_id = 'abandon'").fetchone() is None

        assert command(db, "claim", "missing-lease", request)["_tag"] == "Claimed"
        peer.execute("DELETE FROM flows_consensus_leases WHERE run_id = 'missing-lease'")
        peer.execute("INSERT INTO flows_consensus_leases (run_id, owner_host_id, owner_pid, owner_nonce) VALUES ('held-run', 'held', 1, 'nonce')")
        peer.commit()
        assert command(db, "activate", "missing-lease", activation) == {"_tag": "ClaimLost"}
        assert peer.execute("SELECT claim_host_id FROM flows_runs WHERE run_id = 'missing-lease'").fetchone() == (None,)
        assert events(peer, "missing-lease") == facts("missing-lease", ["claimed"])
        assert command(db, "claim", "held-run", request) == {"_tag": "HeartbeatFresh"}

        def compete(index):
            claimant = {**owner, "pid": index}
            result = command(db, "claim", "competing", {**request, "claimant": claimant})
            return claimant, result["_tag"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(compete, range(12)))
        assert sorted(tag for _, tag in results) == ["AlreadyClaimed"] * 11 + ["Claimed"]
        winner = next(claimant for claimant, tag in results if tag == "Claimed")
        assert events(peer, "competing") == facts("competing", ["claimed"], winner)

        seed = 62983
        random = Random(seed)
        for index in range(64):
            run = f"generated-{index}"
            command(db, "create", run, {})
            status = random.choice(("pending", "suspended", "running", "completed", "failed", "cancelled"))
            now = random.choice((30000, 32000, 45000))
            beat = random.choice((now - 30001, now - 30000, now - 29999, now + 1, 8000)) if status == "running" else None
            if beat is not None:
                beat = max(0, beat)
            incumbent = owner if status == "running" else None
            snapshot = {"status": status, "owner": incumbent, "heartbeatAtMs": beat}
            expected = snapshot if random.randrange(3) else pending
            has_claim = random.randrange(5) == 0
            lease = random.choice(("free", "free", "claimed", "held"))
            peer.execute("""UPDATE flows_runs SET status = ?, owner_host_id = ?, owner_pid = ?, owner_nonce = ?,
                heartbeat_at_ms = ?, claim_host_id = ?, claim_pid = ?, claim_nonce = ?, claimed_at_ms = ?
                WHERE run_id = ?""", (status, *(owner.values() if incumbent else (None, None, None)), beat,
                *(owner.values() if has_claim else (None, None, None)), 9 if has_claim else None, run))
            if lease == "claimed":
                peer.execute("INSERT INTO flows_consensus_leases (run_id, claim_host_id) VALUES (?, 'other')", (run,))
            elif lease == "held":
                peer.execute("INSERT INTO flows_consensus_leases (run_id, owner_host_id) VALUES (?, 'other')", (run,))
            peer.commit()
            eligible = status in {"pending", "suspended"} and snapshot == expected
            if has_claim or (eligible and lease == "claimed"):
                want = {"_tag": "AlreadyClaimed"}
            elif (beat is not None and beat + 30000 >= now) or (eligible and lease == "held"):
                want = {"_tag": "HeartbeatFresh"}
            elif eligible:
                want = {"_tag": "Claimed", "claimedAtMs": now}
            else:
                want = {"_tag": "SnapshotChanged"}
            actual = command(db, "claim", run, {"expected": expected, "claimant": owner, "nowMs": now})
            assert actual == want, (seed, index, snapshot, expected, lease, has_claim, want, actual)
            assert len(events(peer, run)) == (1 if want["_tag"] == "Claimed" else 0), (seed, index)

        reject = """CREATE TRIGGER reject_fact AFTER INSERT ON flows_journal_events
            BEGIN SELECT RAISE(ABORT, 'fixture rejects fact'); END;"""
        peer.executescript(reject)
        before = peer.execute("SELECT revision FROM flows_run_source").fetchone()
        command(db, "claim", "rollback", request, error="persistence_failed (journal")
        assert peer.execute("SELECT claim_host_id FROM flows_runs WHERE run_id = 'rollback'").fetchone() == (None,)
        assert peer.execute("SELECT 1 FROM flows_consensus_leases WHERE run_id = 'rollback'").fetchone() is None
        assert peer.execute("SELECT revision FROM flows_run_source").fetchone() == before
        assert events(peer, "rollback") == []
        peer.execute("DROP TRIGGER reject_fact")
        peer.commit()
        assert command(db, "claim", "rollback", request)["_tag"] == "Claimed"
        peer.executescript(reject)
        command(db, "activate", "rollback", activation, error="persistence_failed (journal")
        command(db, "abandon-claim", "rollback", abandon, error="persistence_failed (journal")
        for table in ("flows_runs", "flows_consensus_leases"):
            assert peer.execute(f"SELECT owner_host_id, claim_host_id, claimed_at_ms FROM {table} WHERE run_id = 'rollback'").fetchone() == (
                None, owner["hostId"], 51,
            )
        assert events(peer, "rollback") == facts("rollback", ["claimed"])
        peer.execute("DROP TRIGGER reject_fact")
        peer.commit()

        run = "explicit-🚀"
        transition = {"owner": owner, "toStatus": "running", "stateJson": '{"step":1}'}
        assert command(db, "transition-owned", "absent", transition) == {"_tag": "NotFound"}
        command(db, "transition-owned", run, {**transition, "stateJson": '{"step":1e999}'}, error="invalid_run")
        assert command(db, "transition-owned", run, {**transition, "owner": {**owner, "nonce": "old"}}) == {
            "_tag": "FenceLost",
        }
        assert command(db, "transition-owned", run, transition) == {"_tag": "Transitioned"}
        assert events(peer, run) == facts(run, ["claimed", "activated"])
        assert peer.execute("SELECT state_json FROM flows_runs WHERE run_id = ?", (run,)).fetchone() == ('{"step":1}',)
        command(db, "transition-owned", run, {**transition, "toStatus": "pending"}, error="invalid_run")
        restore = {**transition, "toStatus": "pending", "guard": {"restorePending": True}}
        assert command(db, "transition-owned", run, {**restore, "stateJson": '{"step": 1}'}) == {"_tag": "GuardFailed"}
        assert command(db, "transition-owned", run, restore) == {"_tag": "Transitioned"}
        assert events(peer, run)[-1] == ("flows.consensus.released", {"runId": run, "owner": owner, "grantedAtMs": None}, {"runId": run})
        assert peer.execute("SELECT status, owner_host_id, finished_at_ms FROM flows_runs WHERE run_id = ?", (run,)).fetchone() == (
            "pending", None, None,
        )
        assert peer.execute("SELECT 1 FROM flows_consensus_leases WHERE run_id = ?", (run,)).fetchone() is None
        assert command(db, "claim", run, request)["_tag"] == "Claimed"
        assert command(db, "activate", run, activation)["_tag"] == "Activated"
        assert command(db, "cancel", run, {})["_tag"] == "CancelRequested"
        assert command(db, "transition-owned", run, {"owner": owner, "toStatus": "completed", "guard": {"cancelRequested": "absent"}}) == {
            "_tag": "GuardFailed",
        }

        # The consensus lease is a separate fence and outranks the request guards. A run
        # row that still names this owner cannot carry a transition the lease refuses.
        def ownership():
            return [peer.execute(f"SELECT * FROM {table} WHERE run_id = ?", (run,)).fetchall()
                    for table in ("flows_runs", "flows_consensus_leases")] + [events(peer, run)]

        peer.execute("CREATE TEMP TABLE held_lease AS SELECT * FROM flows_consensus_leases WHERE run_id = ?", (run,))
        for divergence in ("UPDATE flows_consensus_leases SET owner_nonce = 'successor' WHERE run_id = ?",
                           "DELETE FROM flows_consensus_leases WHERE run_id = ?"):
            assert peer.execute(divergence, (run,)).rowcount == 1
            peer.commit()
            before = ownership()
            for request_state in ("absent", "present"):
                assert command(db, "transition-owned", run, {
                    "owner": owner, "toStatus": "completed", "guard": {"cancelRequested": request_state},
                }) == {"_tag": "FenceLost"}
                assert ownership() == before
            peer.execute("DELETE FROM flows_consensus_leases WHERE run_id = ?", (run,))
            peer.execute("INSERT INTO flows_consensus_leases SELECT * FROM held_lease")
            peer.commit()

        claimant = {**owner, "pid": 941}
        for table in ("flows_runs", "flows_consensus_leases"):
            peer.execute(f"""UPDATE {table} SET claim_host_id = ?, claim_pid = ?, claim_nonce = ?, claimed_at_ms = 60
                WHERE run_id = ?""", (*claimant.values(), run))
        peer.executescript("""
            CREATE TRIGGER reject_claim_release AFTER INSERT ON flows_journal_events
            WHEN NEW.event_type = 'flows.consensus.released' AND json_extract(NEW.payload_json, '$.grantedAtMs') = 60
            BEGIN SELECT RAISE(ABORT, 'fixture rejects claim release'); END;
        """)
        before = events(peer, run)
        cancel = {"owner": owner, "toStatus": "cancelled", "guard": {"cancelRequested": "present"}}
        command(db, "transition-owned", run, cancel, error="persistence_failed (journal")
        assert events(peer, run) == before
        for table in ("flows_runs", "flows_consensus_leases"):
            assert peer.execute(f"SELECT owner_pid, claim_pid FROM {table} WHERE run_id = ?", (run,)).fetchone() == (18, 941)
        peer.execute("DROP TRIGGER reject_claim_release")
        peer.commit()
        assert command(db, "transition-owned", run, cancel) == {"_tag": "Transitioned"}
        assert peer.execute("SELECT owner_pid, claim_pid, status, finished_at_ms IS NOT NULL FROM flows_runs WHERE run_id = ?",
                            (run,)).fetchone() == (None, None, "cancelled", 1)
        assert peer.execute("SELECT 1 FROM flows_consensus_leases WHERE run_id = ?", (run,)).fetchone() is None
        assert events(peer, run)[-2:] == [
            ("flows.consensus.released", {"runId": run, "owner": owner, "grantedAtMs": None}, {"runId": run}),
            ("flows.consensus.released", {"runId": run, "owner": claimant, "grantedAtMs": 60}, {"runId": run}),
        ]

print("Run ownership passed claim, activate, abandon, guarded transitions, rollback and 64 generated cases (seed 62983).")
