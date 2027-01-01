"""Drive a registered execution from separate processes and count the actual acquisitions."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time


def check(directory: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / "hosted 雪.db"
    program = [root / "dist/durable-flow", db, root / "dist/smithers-blood"]

    def call(*args: str, trace: str = "", code: int = 0) -> str:
        done = subprocess.run([*program, *args], cwd=directory, env={"BLOOD_JOBS": "1"},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=20)
        assert (done.returncode, done.stderr) == (code, trace), done
        return done.stdout.rstrip("\n")

    def due_now() -> None:
        before = time.time_ns() // 1_000_000
        at = json.loads(call("wake"))
        assert before <= at <= time.time_ns() // 1_000_000, at

    def counts() -> tuple[int, int, int]:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
            events = dict(reader.execute("SELECT event_type, count(*) FROM flows_journal_events GROUP BY event_type"))
            assert events["flows.consensus.claimed"] == events["flows.consensus.released"], events
            return (events["flows.consensus.claimed"], events["flows.engine.attempt-finished"],
                    events.get("flows.engine.deferred-consumed", 0))

    assert call("wake") == "null"
    assert json.loads(call("submit", "Cora"))["status"] == "pending"
    due_now()
    assert json.loads(call("drive", "Cora", trace="running draft\n")) == {"_tag": "Parked"}
    assert counts() == (1, 1, 0)
    assert call("wake") == "null"
    assert call("drive", "other", trace="plan_changed\n", code=2) == ""
    assert json.loads(call("drive", "Cora")) == {"_tag": "Parked"}
    assert counts() == (1, 1, 0)
    assert call("approve") == "approved"
    due_now()
    settled = json.loads(call("drive", "Cora", trace="running publish\n"))
    assert settled == {"_tag": "Settled", "status": "completed"}
    assert call("wake") == "null"
    assert json.loads(call("drive", "Cora")) == settled
    assert json.loads(call("poll"))["outputs"][-1] == {"id": "publish", "value": "Approved: Hello, Cora!"}
    assert counts() == (2, 2, 1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="durable-hosted-") as scratch:
        check(Path(scratch))
    print("ok: only two due hosted drives acquired the run, one completion delivered and consumed")
