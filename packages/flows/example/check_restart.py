"""Exercise the public Blood consumer in fresh processes, then read the real engine journal."""

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def check(directory: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / "letter 雪.db"
    program = [root / "dist/durable-flow", db, root / "dist/smithers-blood"]

    def call(*args: str, stderr: str = "", code: int = 0) -> str:
        run = subprocess.run(
            [*program, *args],
            cwd=directory,
            env={"BLOOD_JOBS": "1"},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert run.returncode == code, (args, run.returncode, run.stderr)
        assert run.stderr == stderr, (args, run.stderr)
        return run.stdout.rstrip("\n")

    receipt = json.loads(call("submit", "Ada"))
    assert receipt["runId"] == "letter-1" and receipt["status"] == "pending"
    assert json.loads(call("submit", "Ada")) == receipt
    assert call("run", "different", stderr="plan_changed\n", code=2) == ""
    assert call("status") == "pending"
    paused = json.loads(call("resume", stderr="running draft\n"))
    assert paused["status"] == "suspended" and paused["waitingToken"]
    assert call("status") == "suspended"
    assert call("approve") == "approved"
    assert call("approve") == "already delivered"
    finished = json.loads(call("resume", stderr="running publish\n"))
    assert finished["status"] == "completed"
    assert {item["id"]: item["value"] for item in finished["outputs"]} == {
        "request": {"recipient": "Ada"},
        "draft": "Hello, Ada!",
        "approval": True,
        "publish": "Approved: Hello, Ada!",
    }
    assert call("status") == "completed"
    assert json.loads(call("resume")) == finished
    assert json.loads(call("run", "Ada")) == finished
    assert call("approve") == "not waiting"

    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
        attempts = reader.execute(
            "SELECT state, attempt, meta_json FROM flows_attempts WHERE run_id = ?", ("letter-1",)
        ).fetchall()
        assert [(state, number) for state, number, _ in attempts] == [("succeeded", 1)] * 2
        owners = [json.loads(meta)["admittedBy"] for _, _, meta in attempts]
        assert len({owner["pid"] for owner in owners}) == 2
        assert len({owner["nonce"] for owner in owners}) == 2
        events = Counter(
            kind for kind, in reader.execute(
                "SELECT event_type FROM flows_journal_events WHERE run_id = ?", ("letter-1",)
            )
        )
        assert events["flows.engine.attempt-started"] == events["flows.engine.attempt-finished"] == 2
        assert events["flows.engine.deferred-completed"] == events["flows.engine.deferred-consumed"] == 1


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="durable-flow-") as scratch:
        check(Path(scratch))
    print("ok: two action processes, two successful attempts, one consumed signal")
