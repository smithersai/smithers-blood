"""Interrupt parked and active runs from a separate process, then verify durable replay."""

from contextlib import closing
import json
from pathlib import Path
import selectors
import sqlite3
import subprocess
import tempfile


def check(directory: Path, active: bool) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / ("active 雪.db" if active else "parked 雪.db")
    program = [root / "dist/durable-flow", db, root / "dist/smithers-blood"]
    options = dict(cwd=directory, env={"BLOOD_JOBS": "1"}, stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def call(*args: str, trace: str = "", code: int = 0) -> str:
        done = subprocess.run([*program, *args], timeout=20, **options)
        assert (done.returncode, done.stderr) == (code, trace), done
        return done.stdout.rstrip("\n")

    def request() -> int:
        receipt = json.loads(call("interrupt"))
        assert receipt["_tag"] == "CancelRequested", receipt
        assert receipt["requestedAtMs"] > 0
        return receipt["requestedAtMs"]

    assert json.loads(call("interrupt")) == {"_tag": "Ignored"}
    assert call("poll", trace="execution_not_found\n", code=2) == ""
    draft = json.loads(call("run", "Cora", trace="running draft\n"))
    assert draft["status"] == "suspended" and draft["waitingToken"]
    assert call("poll") == "null"
    # A fresh drive restores committed action outputs. A live drive also
    # holds its input and the approval it has already consumed.
    expected = [{"id": "draft", "value": "Hello, Cora!"}]
    assert draft["outputs"] == [{"id": "request", "value": {"recipient": "Cora"}}, *expected]
    if active:
        assert call("approve") == "approved"
        expected = [*draft["outputs"], {"id": "approval", "value": True}]
        with subprocess.Popen([*program, "hold"], **options) as worker:
            try:
                with selectors.DefaultSelector() as ready:
                    ready.register(worker.stderr, selectors.EVENT_READ)
                    assert ready.select(20), "publish never started"
                    assert worker.stderr.readline() == "holding publish\n"
                timestamp = request()
                out, trace = worker.communicate(timeout=20)
                assert (worker.returncode, trace) == (0, "interrupted publish\n"), (out, trace)
                stopped = json.loads(out)
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait(5)
    else:
        timestamp = request()
        assert call("status") == "suspended"
        assert json.loads(call("interrupt")) == {"_tag": "AlreadyRequested", "requestedAtMs": timestamp}
        assert call("approve") == "not waiting"
        stopped = json.loads(call("resume"))

    assert stopped == {"status": "cancelled", "outputs": expected}, stopped
    assert call("status") == "cancelled"
    assert call("poll") == "null"
    assert json.loads(call("interrupt")) == {"_tag": "Terminal", "status": "cancelled"}
    assert json.loads(call("resume")) == stopped
    assert json.loads(call("run", "Cora")) == stopped
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
        row = reader.execute("SELECT status, cancel_requested_at_ms FROM flows_runs").fetchall()
        assert row == [("cancelled", timestamp)], row
        # The interrupted handler did not return a known result. Keep the
        # admission open in history without claiming a successful publish.
        attempts = reader.execute("SELECT state, attempt FROM flows_attempts ORDER BY state").fetchall()
        assert attempts == ([("running", 1)] if active else []) + [("succeeded", 1)], attempts
        events = dict(reader.execute("SELECT event_type, count(*) FROM flows_journal_events GROUP BY event_type"))
        assert events["flows.engine.attempt-started"] == len(attempts), events
        assert events["flows.engine.attempt-finished"] == 1, events
        assert events.get("flows.engine.deferred-consumed", 0) == int(active), events
        assert events["flows.consensus.claimed"] == events["flows.consensus.released"], events


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="durable-interrupt-") as scratch:
        for active in (False, True):
            check(Path(scratch), active)
    print("ok: parked and active workers cancelled across processes, no publish result or duplicate attempt")
