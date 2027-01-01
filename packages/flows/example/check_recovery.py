"""Interrupt a replayable action, keep a live owner fenced and recover it after exit."""

from contextlib import closing
import json
from pathlib import Path
import runpy
import selectors
import signal
import sqlite3
import subprocess
import tempfile
import time


def check(directory: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / "letter 雪.db"
    program = [root / "dist/durable-flow", db, root / "dist/smithers-blood"]
    options = dict(cwd=directory, env={"BLOOD_JOBS": "1"}, stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def call(*args: str, trace: str = "", code: int = 0) -> str:
        done = subprocess.run([*program, *args], timeout=20, **options)
        assert (done.returncode, done.stderr) == (code, trace), done
        if code:
            assert not done.stdout, done
        return done.stdout.rstrip("\n")

    def refuse(reason: str) -> None:
        call("recover", trace=reason + "\n", code=2)

    refuse("run_not_found")
    assert json.loads(call("submit", "Ada"))["status"] == "pending"
    refuse("recovery_precondition_changed")
    assert json.loads(call("resume", trace="running draft\n"))["status"] == "suspended"
    refuse("recovery_precondition_changed")
    assert call("approve") == "approved"

    def stamp(age: int) -> None:
        # Change only the two heartbeat timestamps in this private fixture.
        now = time.time_ns() // 1_000_000
        with closing(sqlite3.connect(db)) as sql, sql:
            for table in ("flows_runs", "flows_consensus_leases"):
                changed = sql.execute(f"UPDATE {table} SET heartbeat_at_ms = ? WHERE run_id = ?",
                                      (now - age, "letter-1"))
                assert changed.rowcount == 1

    def snapshot():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
            return [reader.execute("SELECT * FROM " + table).fetchall() for table in
                    ("flows_runs", "flows_consensus_leases", "flows_attempts", "flows_journal_events")]

    with subprocess.Popen([*program, "hold"], **options) as worker:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(worker.stderr, selectors.EVENT_READ)
                assert selector.select(20), "the publish action never started"
                assert worker.stderr.readline() == "holding publish\n"
            worker.send_signal(signal.SIGSTOP)
            # Allow an already admitted pulse to finish before aging the lease.
            time.sleep(2.75)
            stamp(31_000)
            before = snapshot()
            refuse("owner_alive")
            assert snapshot() == before
        finally:
            worker.kill()
            worker.wait(5)
        assert worker.returncode == -signal.SIGKILL
    stamp(0)
    before = snapshot()
    refuse("recovery_precondition_changed")
    assert snapshot() == before
    stamp(31_000)
    before = snapshot()
    call("resume", trace="busy\n", code=2)
    assert snapshot() == before

    result = json.loads(call("recover", trace="running publish\n"))
    assert result["status"] == "completed"
    output = {item["id"]: item["value"] for item in result["outputs"]}
    assert output["approval"] is True and output["publish"] == "Approved: Hello, Ada!"
    before = snapshot()
    refuse("recovery_precondition_changed")
    assert json.loads(call("resume")) == result
    assert snapshot() == before
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
        attempts = reader.execute("SELECT state, attempt FROM flows_attempts").fetchall()
        assert attempts == [("succeeded", 1)] * 2, attempts
        events = dict(reader.execute("SELECT event_type, count(*) FROM flows_journal_events GROUP BY event_type"))
        assert events["flows.consensus.stolen"] == 1, events
        assert events["flows.engine.attempt-started"] == events["flows.engine.attempt-finished"] == 2, events
        assert events["flows.engine.deferred-consumed"] == 1, events


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="durable-recovery-") as scratch:
        check(Path(scratch))
    print("ok: live and fresh owners preserved, one local takeover, one approval, two settled attempts")

    # Cover both intentional cancellation and unplanned worker exit on every host.
    runpy.run_path(str(Path(__file__).with_name("check_interrupt.py")), run_name="__main__")
    runpy.run_path(str(Path(__file__).with_name("check_hosted.py")), run_name="__main__")
