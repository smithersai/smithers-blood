"""Re-ask in a new process and interoperate with the standard Blood approval store."""

import base64
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def token(attempt):
    # DurableDeferred.tokenFromExecutionId(HumanTask.deferred(name, attempt)).
    raw = compact(["reviewed-letter", "review-1", f"WaitFor/publish#雪#{attempt}"])
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def check(directory: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    db = directory / "review.db"
    helper = root / "dist/smithers-blood"
    review = [root / "dist/durable-flow", db, helper, "review"]

    def invoke(*args, body=None, stderr="", code=0):
        result = subprocess.run(
            args,
            cwd=directory,
            env={"BLOOD_JOBS": "1"},
            input="" if body is None else compact(body),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        assert result.returncode == code and result.stderr == stderr, (args, result)
        if code:
            assert not result.stdout
            return
        return json.loads(result.stdout)

    def engine_answer(address, value, principal):
        return invoke(
            helper, "human-task", "answer", "--state", db, "--principal", principal, "--json",
            body={"token": address, "value": value},
        )

    def question(attempt):
        expected = {
            "task": "human", "name": "publish#雪", "kind": "confirm", "prompt": "Approve this letter?",
            "attempt": attempt, "maxAttempts": 3, "allowedPrincipals": ["local-reviewer"],
        }
        assert invoke(*review, "question") == expected
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
            parked = reader.execute(
                "SELECT waiting_reason, waiting_token, waiting_request FROM flows_runs WHERE run_id='review-1'"
            ).fetchone()
            assert parked == ("approval", token(attempt), compact(expected)), parked

    first = invoke(*review, "run", "Ada", stderr="running draft\n")
    assert first["status"] == "suspended" and first["waitingToken"] == token(1)
    question(1)
    invoke(*review, "answer", "not-a-token", "true", stderr="token_invalid\n", code=2)
    invoke(*review, "answer", token(1), "{", stderr="invalid_json\n", code=2)
    assert engine_answer(token(1), True, "guest") == {"_tag": "Forbidden"}
    assert invoke(*review, "answer", token(2), "true") == {"_tag": "NotWaiting"}
    assert invoke(*review, "answer", token(1), compact("yes, ship it")) == {"_tag": "Completed"}
    assert engine_answer(token(1), True, "local-reviewer") == {"_tag": "Existing"}
    second = invoke(*review, "resume")
    assert second["status"] == "suspended" and second["waitingToken"] == token(2)
    assert second["wakeAt"] == first["wakeAt"]
    question(2)
    assert invoke(*review, "answer", token(1), "true") == {"_tag": "NotWaiting"}
    assert engine_answer(token(2), True, "local-reviewer") == {"_tag": "Completed"}
    assert invoke(*review, "answer", token(2), "false") == {"_tag": "Existing"}
    done = invoke(*review, "resume", stderr="running publish\n")
    assert done["status"] == "completed"
    assert {item["id"]: item["value"] for item in done["outputs"]} == {
        "request": {"recipient": "Ada"}, "draft": "Hello, Ada!",
        "approval": True, "publish": "Approved: Hello, Ada!",
    }
    assert invoke(*review, "answer", token(2), "false") == {"_tag": "NotWaiting"}
    assert invoke(*review, "question") is None
    assert invoke(*review, "resume") == invoke(*review, "run", "Ada") == done

    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as reader:
        attempts = reader.execute(
            "SELECT state, attempt, meta_json FROM flows_attempts WHERE run_id='review-1'"
        ).fetchall()
        assert [(state, number) for state, number, _ in attempts] == [("succeeded", 1)] * 2
        assert len({json.loads(meta)["admittedBy"]["pid"] for _, _, meta in attempts}) == 2
        refusals = reader.execute(
            "SELECT payload_json FROM flows_journal_events "
            "WHERE run_id='review-1' AND event_type='flows.blood.human-task-rejected'"
        ).fetchall()
        assert len(refusals) == 1 and "yes, ship it" not in refusals[0][0]
        rejection = json.loads(refusals[0][0])
        assert rejection["attempt"] == 1 and rejection["deferredName"] == "WaitFor/publish#雪#1"
        clocks = reader.execute(
            "SELECT clock_name, due_at_ms, completed_at_ms FROM flows_clock_deadlines"
        ).fetchall()
        assert len(clocks) == 1 and clocks[0][:2] == ("HumanTask/publish#雪/timeout", first["wakeAt"])
        assert clocks[0][2] is not None


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="durable-review-") as scratch:
        check(Path(scratch).resolve())
    print("ok: two approval attempts, one deadline, one rejection, one publication")
