"""A public flows consumer resumes a real failed attempt under a fresh virtual clock."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def check(directory: Path, expire: bool) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / ("expired.db" if expire else "read 雪.db")
    program = [root / "dist/durable-flow", db, root / "dist/smithers-blood", "retry"]

    def call(mode: str, trace: str = "", code: int = 0) -> dict | None:
        result = subprocess.run(
            [*program, mode],
            cwd=directory,
            env={"BLOOD_JOBS": "1"},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert result.returncode == code, (mode, result.returncode, result.stderr)
        assert result.stderr == trace, (mode, result.stderr)
        if code:
            assert not result.stdout
            return None
        return json.loads(result.stdout)

    def attempts() -> list[sqlite3.Row]:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
            reader.row_factory = sqlite3.Row
            return reader.execute(
                """SELECT attempt, step_key_digest, state, started_at_ms, finished_at_ms,
                          error_json, outcome_json, meta_json
                   FROM flows_attempts WHERE run_id = ? ORDER BY attempt""",
                ("retry-1",),
            ).fetchall()

    call("hold", "fetch 1\nclock_unavailable\n", 2)
    first = attempts()
    assert len(first) == 1 and first[0]["state"] == "failed" and first[0]["attempt"] == 1
    error = {"_tag": "Busy", "code": "429", "attempt": 1, "retryAfterMillis": 13}
    cause = {"reasons": [{"_tag": "Fail", "error": error}]}
    assert json.loads(first[0]["error_json"]) == cause
    call("changed", "plan_changed\n", 2)
    assert attempts() == first

    if expire:
        result = call("expire")
        assert result == {
            "status": "failed",
            "outputs": [{"id": "source", "value": "雪"}],
            "failedStep": "data",
            "cause": cause,
        }
        assert attempts() == first
    else:
        result = call("resume", "fetch 2\nfetch 3\n")
        assert result == {
            "status": "completed",
            "outputs": [{"id": "source", "value": "雪"}, {"id": "data", "value": "loaded 雪"}],
        }
        rows = attempts()
        assert rows[:1] == first
        assert [(r["attempt"], r["state"], r["started_at_ms"], r["finished_at_ms"]) for r in rows] == [
            (1, "failed", 0, 0), (2, "failed", 13, 13), (3, "succeeded", 33, 33)
        ]
        assert len({row["step_key_digest"] for row in rows}) == 1
        owners = [json.loads(row["meta_json"])["admittedBy"] for row in rows]
        for field in ("pid", "nonce"):
            assert owners[0][field] != owners[1][field] == owners[2][field]
    before = attempts()
    assert call("resume") == result
    assert attempts() == before


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="flows-retry-") as scratch:
        check(Path(scratch), expire=False)
        check(Path(scratch), expire=True)
    print("ok: durable retry, policy drift, expiry and terminal replay in fresh processes")
