"""Drive both branches in fresh CLI processes and inspect the recorded SQLite attempts."""

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def check(directory: Path, language: str, other: str, text: str) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / f"greeting {language}.db"
    command = [root / "dist/durable-flow", db, root / "dist/smithers-blood", "branch"]

    def call(*args: str, stderr: str = "", code: int = 0) -> str:
        result = subprocess.run(
            [*command, *args], cwd=directory, env={"BLOOD_JOBS": "1"},
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=20,
        )
        assert (result.returncode, result.stderr) == (code, stderr), (args, result)
        return result.stdout.rstrip("\n")

    original = "  Zoë  "
    waiting = json.loads(call("run", original, stderr="running clean\n"))
    assert waiting["status"] == "suspended" and waiting["waitingToken"]
    assert call(language) == "selected"
    assert call(other) == "already selected"
    # Change just the English action, including when French has been selected.
    assert call("changed", stderr="plan_changed\n", code=2) == ""
    assert call("run", "someone else", stderr="plan_changed\n", code=2) == ""
    finished = json.loads(call("resume", stderr=f"running {language}\nrunning message\n"))
    assert finished["status"] == "completed"
    assert finished["skippedSteps"] == [f"{other}/name", other]
    assert {entry["id"]: entry["value"] for entry in finished["outputs"]} == {
        "request": original, "clean": "Zoë", "language": language,
        f"{language}/name": "Zoë", language: text, "message": {"language": language, "text": text},
    }
    assert json.loads(call("resume")) == finished
    assert json.loads(call("run", original)) == finished
    assert call(other) == "not waiting"

    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as db_handle:
        attempts = db_handle.execute(
            "SELECT state, attempt, meta_json FROM flows_attempts WHERE run_id = ?", ("greeting-1",)
        ).fetchall()
        assert [(state, number) for state, number, _ in attempts] == [("succeeded", 1)] * 3
        owners = [json.loads(raw)["admittedBy"] for _, _, raw in attempts]
        # One action before parking and exactly two in the new process.
        for field in ("pid", "nonce"):
            assert sorted(Counter(owner[field] for owner in owners).values()) == [1, 2]
        events = Counter(
            kind for kind, in db_handle.execute(
                "SELECT event_type FROM flows_journal_events WHERE run_id = ?", ("greeting-1",)
            )
        )
        assert events["flows.engine.attempt-started"] == events["flows.engine.attempt-finished"] == 3
        assert events["flows.engine.deferred-completed"] == events["flows.engine.deferred-consumed"] == 1


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="flows-branch-") as tmp:
        check(Path(tmp).resolve(), "fr", "en", "Bonjour, Zoë !")
        check(Path(tmp).resolve(), "en", "fr", "Hello, Zoë!")
    print("Both greeting branches, changed registrations, process restarts and recorded attempts passed.")
