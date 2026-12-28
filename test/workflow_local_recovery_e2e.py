"""Reclaim a proven-dead local owner through the normal running-workflow claim."""

import json
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
host = "unique-watch-pid-namespace"


def now():
    return time.time_ns() // 1_000_000


def request(run, action, host_id):
    return {"runId": run, "hostId": host_id, "definition": {"name": "Recovery", "steps": [
        {"node": {"id": run, "kind": "step", "priority": 0, "dependsOn": []}, "action": action, "input": None},
    ]}}


def wait_for(condition, description, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = condition()
        if result:
            return result
        time.sleep(0.025)
    raise AssertionError(description)


with tempfile.TemporaryDirectory(prefix="blood-workflow-recovery-") as directory:
    home = Path(directory).resolve()
    db, observations = home / "state.sqlite", home / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as sql:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql", "journal_consensus_v6.sql",
                        "deferred_store.sql"):
            sql.executescript((fixtures / fixture).read_text())
    paused = [binary, "workflow-example", db, observations, "--pause"]
    children = []

    def call(args, payload):
        response = subprocess.run([binary, *args], input=json.dumps(payload).encode(), capture_output=True, timeout=20)
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    def launch(run, action="summarize", host_id=host):
        proc = subprocess.Popen(paused, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        children.append(proc)
        proc.stdin.write(json.dumps(request(run, action, host_id)).encode())
        proc.stdin.close()
        marker = observations / f"{proc.pid}-1-{action}"
        wait_for(marker.exists, f"{run} did not reach its handler")
        return proc

    def kill(proc):
        proc.kill()
        assert proc.wait(5) == -signal.SIGKILL

    def age(*runs):
        at = now() - 31_000
        with sqlite3.connect(db) as sql:
            sql.executemany("UPDATE flows_runs SET heartbeat_at_ms = ? WHERE run_id = ?", [(at, run) for run in runs])
            sql.executemany("UPDATE flows_consensus_leases SET heartbeat_at_ms = ? WHERE run_id = ?", [(at, run) for run in runs])

    def runs():
        with sqlite3.connect(db) as sql:
            return {id_: (status, pid) for id_, status, pid in sql.execute("SELECT run_id,status,owner_pid FROM flows_runs")}

    log = home / "watch.out"
    errors = home / "watch.err"

    def outcomes():
        return {item["runId"]: item for item in all_outcomes()}

    def all_outcomes():
        return [item for line in log.read_text().split("\n")[:-1] if line for item in json.loads(line)["runs"]]

    try:
        live = launch("a-live")
        live.send_signal(signal.SIGSTOP)
        dead = launch("b-dead")
        foreign = launch("c-foreign", host_id="other-pid-namespace")
        fresh = launch("d-fresh")
        uncertain = launch("e-irreversible", action="publish-external")
        for worker in (dead, foreign, fresh, uncertain):
            kill(worker)
        # A pulse admitted before SIGSTOP or SIGKILL may still finish. Wait
        # beyond its bounded child-process budget before publishing stale leases.
        time.sleep(2.75)
        age("a-live", "b-dead", "c-foreign", "e-irreversible")

        template = request("claim-template", "count-lines", host)
        template["definition"]["steps"][0]["input"] = "waiting"
        assert call(["workflow-example", db, observations], template)["status"] == "completed"
        parked_request = request("j-parked-claim", "system/wait-for", host)
        parked_request["definition"]["steps"][0]["input"] = {"name": "review"}
        parked = call(["workflow-example", db, observations], parked_request)
        with sqlite3.connect(db) as sql:
            state_json = sql.execute("SELECT state_json FROM flows_runs WHERE run_id = 'claim-template'").fetchone()[0]
            state = json.loads(state_json)
            del state["result"]
            for name in ("f-dead-claim", "g-live-claim", "h-foreign-claim", "i-fresh-claim"):
                sql.execute("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'pending',1,?)",
                            (name, json.dumps(state)))
        claim_slots = [
            ("f-dead-claim", dead.pid, host, now() - 31_000, "pending"),
            ("g-live-claim", live.pid, host, now() - 31_000, "pending"),
            ("h-foreign-claim", foreign.pid, "other-pid-namespace", now() - 31_000, "pending"),
            ("i-fresh-claim", fresh.pid, host, now(), "pending"),
            ("j-parked-claim", dead.pid, host, now() - 31_000, "suspended"),
        ]
        for run_id, pid, claimant_host, at, status in claim_slots:
            claimed = call(["runs", "claim", run_id, "--state", db, "--json"], {
                "expected": {"status": status, "owner": None, "heartbeatAtMs": None},
                "claimant": {"hostId": claimant_host, "pid": pid, "nonce": f"claim-{run_id}"}, "nowMs": at,
            })
            assert claimed == {"_tag": "Claimed", "claimedAtMs": at}
        with log.open("wb") as out, errors.open("wb") as err:
            watcher = subprocess.Popen([binary, "workflow-watch", db, observations],
                                       stdin=subprocess.PIPE, stdout=out, stderr=err)
            children.append(watcher)
            watcher.stdin.write(json.dumps({"hostId": host, "limit": 1, "pollMillis": 50, "recoverLocal": True}).encode())
            watcher.stdin.close()
            seen = wait_for(lambda: outcomes() if {"a-live", "b-dead", "e-irreversible"} <= outcomes().keys() else None,
                            "watcher did not visit both stale owners beyond the live head row")
            assert seen["b-dead"] == {"runId": "b-dead", "reason": "recovery", "status": "completed"}
            assert seen["e-irreversible"] == {
                "runId": "e-irreversible", "reason": "recovery", "error": "unresolved_attempt",
            }
            assert seen["a-live"] == {"runId": "a-live", "reason": "recovery", "error": "owner_alive"}
            assert not {"c-foreign", "d-fresh"} & seen.keys()
            view = runs()
            assert view["b-dead"] == ("completed", None)
            assert view["a-live"] == ("running", live.pid)
            assert view["c-foreign"] == ("running", foreign.pid)
            assert view["d-fresh"] == ("running", fresh.pid)
            assert view["e-irreversible"] == ("suspended", None)
            assert len(list(observations.glob("*-publish-external"))) == 1
            assert (observations / f"{watcher.pid}-1-summarize").read_text() == "b-dead"
            wait_for(lambda: any(item == {"runId": "f-dead-claim", "reason": "pending", "status": "completed"}
                                 for item in all_outcomes()), "a recovered pending claim did not enter normal admission")
            live_claim = {"runId": "g-live-claim", "reason": "claim-recovery", "error": "owner_alive"}
            wait_for(lambda: live_claim in all_outcomes(), "watch did not check the stale claim of a live process")
            for name in ("f-dead-claim", "j-parked-claim"):
                cleared = {"runId": name, "reason": "claim-recovery", "status": "released"}
                wait_for(lambda: cleared in all_outcomes(), f"{name} did not have its claim released")
            with sqlite3.connect(db) as sql:
                assert sql.execute("SELECT waiting_reason FROM flows_runs WHERE run_id = 'e-irreversible'").fetchone() == ("quarantine",)
                assert sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'b-dead' AND state = 'succeeded'").fetchone() == (1,)
                assert sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'e-irreversible' AND state = 'running'").fetchone() == (1,)
                assert sql.execute("""SELECT status,waiting_reason,waiting_token,claim_pid FROM flows_runs
                    WHERE run_id = 'j-parked-claim'""").fetchone() == ("suspended", "event", parked["waitingToken"], None)
                for name, pid in (("g-live-claim", live.pid), ("h-foreign-claim", foreign.pid), ("i-fresh-claim", fresh.pid)):
                    assert sql.execute("SELECT status,claim_pid FROM flows_runs WHERE run_id=?", (name,)).fetchone() == ("pending", pid)
                for name in ("f-dead-claim", "j-parked-claim"):
                    assert sql.execute("""SELECT count(*) FROM flows_journal_events
                        WHERE event_type='flows.consensus.expired' AND json_extract(payload_json,'$.runId')=?""",
                                       (name,)).fetchone() == (1,)
            assert call(["deferred", "signal", "--state", db, "--json"],
                        {"token": parked["waitingToken"], "value": True})["_tag"] == "Completed"
            wait_for(lambda: runs()["j-parked-claim"] == ("completed", None),
                     "a released suspended claim did not wake on its original token")
            assert watcher.poll() is None, errors.read_text()
            db.rename(home / "retired.sqlite")
            assert watcher.wait(10) == 1
            # The move can land after the watcher's file check. SQLite then cannot open the file, or sees that it moved.
            failure = json.loads(errors.read_text().splitlines()[-1])
            assert failure["error"] == "persistence_failed", failure
            assert failure["stage"] == "filesystem" or failure["sqliteCode"] in (14, 1032), failure
            missing = subprocess.run([binary, "workflow-watch", db, observations], capture_output=True, timeout=10,
                                     input=json.dumps({"hostId": host, "recoverLocal": True}).encode())
            assert missing.returncode == 1 and json.loads(missing.stderr)["stage"] == "filesystem", missing
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(10)
            if child.stdout:
                child.stdout.close()
            if child.stderr:
                child.stderr.close()

print("Local recovery passed SIGKILL replay, live and foreign holder refusal, stale unactivated claims, and irreversible intent preservation.")
