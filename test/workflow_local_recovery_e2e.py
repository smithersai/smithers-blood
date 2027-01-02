"""Reclaim a proven-dead local owner through the normal running-workflow claim."""

import hashlib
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
        interrupted = launch("k-interrupted")
        for worker in (dead, foreign, fresh, uncertain, interrupted):
            kill(worker)
        # A pulse admitted before SIGSTOP or SIGKILL may still finish. Wait
        # beyond its bounded child-process budget before publishing stale leases.
        time.sleep(2.75)
        age("a-live", "b-dead", "c-foreign", "e-irreversible", "k-interrupted")

        # An interrupted worker was running a previous version. Retain its
        # exact admission, unresolved attempt and original request timestamp.
        def workflow_key(definition, version):
            material = {"kind": "blood-workflow/v1", "definition": definition,
                        "declarations": [{"version": version, "replayable": True}]}
            data = json.dumps(material, sort_keys=True, separators=(",", ":")).encode()
            return "key1_" + hashlib.sha256(data).hexdigest()

        with sqlite3.connect(db) as sql:
            saved = json.loads(sql.execute("SELECT state_json FROM flows_runs WHERE run_id='k-interrupted'").fetchone()[0])
            assert saved["bloodWorkflow"] == workflow_key(saved["definition"], "1"), saved
            old_key = workflow_key(saved["definition"], "0")
            sql.execute("UPDATE flows_runs SET state_json=json_set(state_json,'$.bloodWorkflow',?) WHERE run_id='k-interrupted'",
                        (old_key,))
        stop = call(["runs", "cancel", "k-interrupted", "--state", db, "--json"], {})
        assert stop["_tag"] == "CancelRequested", stop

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
            wait_for(lambda: outcomes().get("k-interrupted") == {
                "runId": "k-interrupted", "reason": "recovery", "status": "cancelled",
            }, "a cancelled owner with a retired handler was not reclaimed")
            view = runs()
            assert view["k-interrupted"] == ("cancelled", None)
            assert call(["workflow-example", db, observations], {"runId": "k-interrupted", "hostId": host}) == {
                "status": "cancelled", "outputs": []}
            assert not any(f.read_text() == "k-interrupted" and not f.name.startswith(f"{interrupted.pid}-")
                           for f in observations.glob("*-summarize"))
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
                assert sql.execute("SELECT state,attempt FROM flows_attempts WHERE run_id='k-interrupted'").fetchall() == [
                    ("running", 1)]
                assert sql.execute("""SELECT json_extract(state_json,'$.bloodWorkflow'), cancel_requested_at_ms, owner_pid
                                      FROM flows_runs WHERE run_id='k-interrupted'""").fetchone() == (
                    old_key, stop["requestedAtMs"], None)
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
            db.rename(home / "retired.sqlite")
            assert watcher.wait(10) == 1
            assert json.loads(errors.read_text().splitlines()[-1])["stage"] == "filesystem"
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
