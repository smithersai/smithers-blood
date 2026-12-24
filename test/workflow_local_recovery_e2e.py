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
        return {item["runId"]: item for line in log.read_text().split("\n")[:-1] if line for item in json.loads(line)["runs"]}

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
            with sqlite3.connect(db) as sql:
                assert sql.execute("SELECT waiting_reason FROM flows_runs WHERE run_id = 'e-irreversible'").fetchone() == ("quarantine",)
                assert sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'b-dead' AND state = 'succeeded'").fetchone() == (1,)
                assert sql.execute("SELECT count(*) FROM flows_attempts WHERE run_id = 'e-irreversible' AND state = 'running'").fetchone() == (1,)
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

print("Local recovery passed SIGKILL replay, live and foreign owner refusal, fresh lease exclusion, and irreversible intent preservation.")
