"""Exercise stale ownership, recovery evidence and atomic takeover."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
from random import Random
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
pending = {"status": "pending", "owner": None, "heartbeatAtMs": None}
incumbent = {"hostId": "fixture-雪", "pid": 33, "nonce": "fixture-old"}
remote = {"hostId": "fixture-peer", "pid": 39, "nonce": "fixture-new"}
local = {**remote, "hostId": incumbent["hostId"]}


def command(verb, run, body, error=None):
    p = subprocess.run([binary, "runs", verb, run, "--state", db, "--json"], input=json.dumps(body).encode(),
                       capture_output=True, timeout=15)
    if error:
        assert p.returncode == 1 and not p.stdout and error in p.stderr.decode(), p
        return None
    assert p.returncode == 0 and not p.stderr, p
    result = json.loads(p.stdout)
    return result.get("_tag", result)


def take(run, verb, who, expected, at, evidence=None):
    request = {"claimant": who, "expected": expected, "nowMs": at}
    if evidence is not None:
        request["evidence"] = evidence
    return command(verb, run, request)


def observation(owner, now, kind="lease-expired"):
    return {"expectedOwner": owner, "checkedAtMs": now, "kind": kind}


def recover(run, claimant, stamp, now, evidence):
    return command("recover-claim", run, {"staleClaimant": claimant, "observer": remote, "claimedAtMs": stamp,
                                          "nowMs": now, "evidence": evidence})


def journal(peer, run):
    stream = "flows.companion/run-store/" + hashlib.sha256(run.encode()).hexdigest()
    return [(kind.removeprefix("flows.consensus."), json.loads(payload)) for kind, payload in peer.execute(
        "SELECT event_type, payload_json FROM flows_journal_events WHERE run_id = ? ORDER BY seq", (stream,)
    )]


def start(run, ts=10):
    command("create", run, {})
    assert take(run, "claim-and-own", incumbent, pending, ts) == "Activated"
    return {"status": "running", "owner": incumbent, "heartbeatAtMs": ts}


def current(peer, run):
    return peer.execute("""SELECT r.status, r.owner_nonce, r.heartbeat_at_ms, l.owner_nonce, l.heartbeat_at_ms,
        r.claim_nonce, l.claim_nonce, r.claimed_at_ms, l.claimed_at_ms
        FROM flows_runs r LEFT JOIN flows_consensus_leases l USING (run_id) WHERE run_id = ?""", (run,)).fetchone()


with tempfile.TemporaryDirectory(prefix="smithers-run-recovery-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")

        run = "expired-🚀"
        expected = start(run)
        assert current(peer, run) == ("running", incumbent["nonce"], 10, incumbent["nonce"], 10, None, None, None, None)
        assert take(run, "claim-and-own", remote, expected, 30010) == "HeartbeatFresh"
        assert take(run, "claim-and-own", remote, expected, 30011) == "EvidenceRequired"
        assert take(run, "steal", remote, expected, 30011, observation(incumbent, 30010)) == "LivenessUnconfirmed"
        assert take(run, "steal", remote, expected, 30011, observation(incumbent, 30011, "same-host-pid-dead")) == "LivenessUnconfirmed"
        assert take(run, "steal", local, expected, 30011, observation(incumbent, 30011, "cross-host-unreachable-stale")) == "LivenessUnconfirmed"
        assert take(run, "steal", remote, expected, 30010, observation(incumbent, 30010)) == "HeartbeatFresh"
        peer.execute("UPDATE flows_consensus_leases SET heartbeat_at_ms = 90000 WHERE run_id = ?", (run,))
        peer.commit()
        assert take(run, "steal", remote, expected, 30011, observation(incumbent, 30011)) == "HeartbeatFresh"
        peer.execute("UPDATE flows_consensus_leases SET heartbeat_at_ms = 10 WHERE run_id = ?", (run,))
        peer.commit()
        assert take(run, "steal", remote, expected, 30011, observation(incumbent, 30011, "cross-host-unreachable-stale")) == "Claimed"
        assert current(peer, run) == ("running", incumbent["nonce"], 10, incumbent["nonce"], 10,
                                      remote["nonce"], remote["nonce"], 30011, 30011)
        assert command("reconfirm", run, {"owner": incumbent, "nowMs": 30012}) == "FenceLost"
        assert recover(run, remote, 30011, 60011, observation(remote, 60011)) == "ClaimFresh"
        assert recover(run, remote, 30010, 60012, observation(remote, 60012)) == "ClaimChanged"
        assert recover(run, remote, 30011, 60012, observation(remote, 60011)) == "LivenessUnconfirmed"
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda _: recover(run, remote, 30011, 60012, observation(remote, 60012)), range(9)))
        assert sorted(outcomes) == ["ClaimChanged"] * 8 + ["Recovered"]
        assert current(peer, run) == ("running", incumbent["nonce"], 10, incumbent["nonce"], 10, None, None, None, None)
        assert take(run, "claim-and-own", remote, expected, 60013, observation(incumbent, 60013)) == "Activated"
        assert current(peer, run) == ("running", remote["nonce"], 60013, remote["nonce"], 60013, None, None, None, None)
        assert [kind for kind, _ in journal(peer, run)] == ["claimed", "activated", "stolen", "expired", "stolen", "activated"]
        assert journal(peer, run)[3][1] == {"runId": run, "owner": remote, "grantedAtMs": 30011}
        assert command("heartbeat", run, {"owner": incumbent, "nowMs": 60014}) == "FenceLost"

        run = "fresh"
        expected = start(run, 9000)
        same_pid = {**local, "pid": incumbent["pid"]}
        assert take(run, "steal", same_pid, expected, 9001, observation(incumbent, 9001, "same-host-pid-dead")) == "HeartbeatFresh"
        assert take(run, "claim-and-own", incumbent, expected, 9001, observation(local, 9001, "same-host-pid-dead")) == "HeartbeatFresh"
        assert take(run, "steal", local, expected, 9001, observation(incumbent, 9001, "same-host-pid-dead")) == "Claimed"
        assert command("activate", run, {"expected": expected, "claimant": local, "claimedAtMs": 9001}) == "Activated"
        assert current(peer, run)[1] == local["nonce"]

        run = "worker-crashed"
        command("create", run, {})
        worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(40)"])
        try:
            crashed = {**incumbent, "pid": worker.pid}
            observer = {**local, "pid": os.getpid()}
            pulse = time.time_ns() // 1_000_000
            assert take(run, "claim-and-own", crashed, pending, pulse) == "Activated"
            worker.kill()
            worker.wait(timeout=5)
            try:
                os.kill(crashed["pid"], 0)
            except ProcessLookupError:
                recovered_at = time.time_ns() // 1_000_000
            else:
                raise AssertionError("the terminated fixture process is still live")
            assert recovered_at - pulse < 30000
            expected = {"status": "running", "owner": crashed, "heartbeatAtMs": pulse}
            assert take(run, "claim-and-own", observer, expected, recovered_at,
                        observation(crashed, recovered_at, "same-host-pid-dead")) == "Activated"
            assert current(peer, run)[1:5] == (observer["nonce"], recovered_at, observer["nonce"], recovered_at)
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=5)

        run = "reacquire"
        expected = start(run)
        revision = peer.execute("SELECT revision FROM flows_run_source").fetchone()[0]
        assert take(run, "claim-and-own", incumbent, expected, 31000) == "Activated"
        assert peer.execute("SELECT revision FROM flows_run_source").fetchone()[0] == revision + 1
        assert [kind for kind, _ in journal(peer, run)][-3:] == ["released", "claimed", "activated"]
        peer.execute("""UPDATE flows_consensus_leases SET claim_host_id = ?1, claim_pid = ?2,
            claim_nonce = ?3, claimed_at_ms = 31100 WHERE run_id = ?4""",
                     (remote["hostId"], remote["pid"], remote["nonce"], run))
        peer.commit()
        before = current(peer, run)
        facts = journal(peer, run)
        assert take(run, "claim-and-own", incumbent, {**expected, "heartbeatAtMs": 31000}, 62000) == "AlreadyClaimed"
        assert current(peer, run) == before and journal(peer, run) == facts

        run = "parked-reservation"
        command("create", run, {})
        assert take(run, "claim", incumbent, pending, 51) == "Claimed"
        peer.execute("UPDATE flows_consensus_leases SET claimed_at_ms = 52 WHERE run_id = ?", (run,))
        peer.commit()
        assert recover(run, incumbent, 51, 31000, observation(incumbent, 31000)) == "ClaimChanged"
        assert current(peer, run)[-2:] == (51, 52)
        peer.execute("UPDATE flows_consensus_leases SET claimed_at_ms = 51 WHERE run_id = ?", (run,))
        peer.commit()
        assert recover(run, incumbent, 51, 31000, observation(incumbent, 31000)) == "Recovered"
        assert peer.execute("SELECT 1 FROM flows_consensus_leases WHERE run_id = ?", (run,)).fetchone() is None
        assert current(peer, run) == ("pending", None, None, None, None, None, None, None, None)

        run = "rollback"
        expected = start(run)
        before = current(peer, run)
        facts = journal(peer, run)
        revision = peer.execute("SELECT revision FROM flows_run_source").fetchone()
        peer.executescript("""
            CREATE TRIGGER refuse_takeover BEFORE INSERT ON flows_journal_events
            WHEN NEW.event_type = 'flows.consensus.activated'
            BEGIN SELECT RAISE(ABORT, 'fixture denies activation fact'); END;
        """)
        command("claim-and-own", run, {"owner": remote, "expected": expected, "nowMs": 40000,
                                      "evidence": observation(incumbent, 40000)}, error="persistence_failed (journal")
        assert current(peer, run) == before and journal(peer, run) == facts
        command("claim-and-own", run, {"owner": incumbent, "expected": expected, "nowMs": 40000},
                error="persistence_failed (journal")
        assert current(peer, run) == before and journal(peer, run) == facts
        assert peer.execute("SELECT revision FROM flows_run_source").fetchone() == revision
        peer.execute("DROP TRIGGER refuse_takeover")
        peer.commit()

        seed = 69379
        rng = Random(seed)
        for index in range(48):
            run = f"generated-{index}"
            ts = rng.randrange(100)
            expected = start(run, ts)
            same_host = rng.choice((True, False))
            same_pid = rng.choice((True, False))
            claimant = {**remote, "hostId": incumbent["hostId"] if same_host else remote["hostId"],
                        "pid": incumbent["pid"] if same_pid else remote["pid"]}
            kind = rng.choice(("lease-expired", "cross-host-unreachable-stale", "same-host-pid-dead"))
            now = ts + rng.choice((0, 29999, 30000, 30001, 30002))
            wrong_reading = rng.randrange(4) == 0
            clock = now + int(wrong_reading)
            mode = "steal"
            valid = not wrong_reading and (kind == "lease-expired" or (kind == "same-host-pid-dead") == same_host)
            permitted = (now - ts > 30000) or (kind == "same-host-pid-dead" and not same_pid)
            want = "Claimed" if valid and permitted else "HeartbeatFresh" if valid else "LivenessUnconfirmed"
            assert take(run, mode, claimant, expected, now, observation(incumbent, clock, kind)) == want, (seed, index)
            row = current(peer, run)
            assert row[1:5] == (incumbent["nonce"], ts, incumbent["nonce"], ts)
            assert row[5] == row[6] == (claimant["nonce"] if want == "Claimed" else None)

print(f"Takeover passed lease, evidence, claim recovery, fence and rollback fixtures with 48 generated scenarios (seed {seed}).")
