"""Reconnect real SQLite runs in fresh processes. The only host is local stdin."""

from contextlib import closing
import json
from pathlib import Path
import select
import sqlite3
import subprocess
import tempfile


def check(directory: Path) -> None:
    dist = Path(__file__).resolve().parents[3] / "dist"
    database = directory / "dispatch 雪.db"
    program = [dist / "durable-markdown", database, dist / "smithers-blood"]
    env = {"BLOOD_JOBS": "1"}

    def call(name, run_id, *args, reply=None, invoked=False, error=None):
        result = subprocess.run(
            [*program, name, run_id, *args],
            cwd=directory,
            env=env,
            input=b"" if reply is None else json.dumps(reply, ensure_ascii=False).encode(),
            capture_output=True,
            timeout=20,
        )
        expected = f"dispatching {name}\n" if invoked else ""
        if error:
            expected += f"{error}\n"
        assert result.stderr == expected.encode(), (args, result.stderr)
        assert result.returncode == (2 if error else 0), (args, result.returncode)
        if error:
            assert result.stdout == b""
            return None
        return json.loads(result.stdout)

    for name in ["review", "quote"]:
        run_id = f"{name}-1"
        prompt = "show 東京\n"
        output = '雪\x00🚀\r\n{"error":"successful string"}'
        assert call(name, run_id, "status") is None
        receipt = call(name, run_id, "submit", prompt)
        assert receipt["runId"] == run_id and receipt["status"] == "pending"
        assert call(name, run_id, "submit", prompt) == receipt
        assert call(name, run_id, "status") == receipt
        call(name, run_id, "run", prompt + "!", error="plan_changed")
        assert call(name, run_id, "resume", reply=output, invoked=True) == output
        assert call(name, run_id, "resume", reply="ignored") == output
        assert call(name, run_id, "run", prompt) == output
        assert call(name, run_id, "status") == {**receipt, "status": "completed"}

    # A dropped reply is an explicit unknown effect. Retrying under a
    # different process cannot turn it into success or call the host again.
    call("quote", "lost", "run", "once", invoked=True, error="unresolved_attempt")
    assert call("quote", "lost", "status")["status"] == "suspended"
    call("quote", "lost", "resume", reply="ignored", error="unresolved_attempt")
    call("quote", "lost", "run", "once", reply="ignored", error="unresolved_attempt")

    # Kill only this fixture after it has entered the host but before a
    # response. The driver has no evidence for taking another owner's lease.
    with subprocess.Popen(
        [*program, "review", "interrupted", "run", "once"],
        cwd=directory,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as worker:
        try:
            assert select.select([worker.stderr], [], [], 15)[0], "host was never entered"
            assert worker.stderr.readline() == b"dispatching review\n"
        finally:
            worker.kill()
            worker.wait(timeout=10)
    call("review", "interrupted", "resume", reply="ignored", error="busy")

    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as reader:
        for run_id, state, boundaries in [
            ("review-1", "succeeded", ["intended", "succeeded"]),
            ("quote-1", "succeeded", ["intended", "succeeded"]),
            ("lost", "running", ["intended", "unknown"]),
            ("interrupted", "running", ["intended"]),
        ]:
            attempts = reader.execute(
                "SELECT state, attempt, meta_json FROM flows_attempts WHERE run_id = ?", (run_id,)
            ).fetchall()
            assert [(s, n) for s, n, _ in attempts] == [(state, 1)], (run_id, attempts)
            meta = json.loads(attempts[0][2])
            assert meta["tier"] == "irreversible" and meta["effectKind"] in ("review", "quote")
            effects = [
                json.loads(row[0])["effect"]
                for row in reader.execute(
                    "SELECT payload_json FROM flows_journal_events "
                    "WHERE run_id = ? AND event_type = 'flows.time-travel.effect-boundary' ORDER BY seq",
                    (run_id,),
                )
            ]
            assert [effect["status"] for effect in effects] == boundaries, (run_id, effects)
            assert len({effect["id"] for effect in effects}) == 1


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
    print("Markdown and skill dispatch passed across process restarts and interruption")
