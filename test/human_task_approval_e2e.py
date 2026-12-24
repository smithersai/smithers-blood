"""Record answers only for the current durable approval under a local principal."""

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
flow = "Release-雪"
question = "release#🚢"
reviewer = "release-reviewer"
deferred_name = f"WaitFor/{question}#1"


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def token(run, *, addressed_flow=flow, addressed_name=deferred_name):
    return base64.urlsafe_b64encode(compact([addressed_flow, run, addressed_name]).encode()).decode().rstrip("=")


def command(args, body, error=None):
    result = subprocess.run([binary, *args], input=compact(body).encode(), capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == error, result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-human-answer-") as scratch:
    filename = Path(scratch).resolve() / "state.sqlite"

    def send(run, value, *, principal=reviewer, address=None, error=None):
        return command(["human-task", "answer", "--state", filename, "--principal", principal, "--json"],
                       {"token": token(run) if address is None else address, "value": value}, error)

    def get(run):
        return command(["deferred", "get", "--state", filename, "--json"], {"token": token(run)})

    with sqlite3.connect(filename) as db:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql",
                        "journal_consensus_v6.sql", "deferred_store.sql"):
            db.executescript((fixtures / fixture).read_text())
        approved = {"task": "human", "name": question, "kind": "confirm", "prompt": "Ship it?",
                    "attempt": 1, "maxAttempts": 10, "allowedPrincipals": [reviewer]}
        for run, reason, status, cancellation, marker in [
            ("race", "approval", "suspended", None, approved),
            ("receipt", "approval", "suspended", None, approved),
            ("not-authorized", "approval", "suspended", None, approved),
            ("revoked", "approval", "suspended", None, approved),
            ("event", "event", "suspended", None, approved),
            ("cancelled", "approval", "suspended", 0, approved),
            ("closed", "approval", "completed", None, approved),
            ("corrupt", "approval", "suspended", None, {**approved, "attempt": 2}),
            ("missing-marker", "approval", "suspended", None, None),
            ("null-allowlist", "approval", "suspended", None, {**approved, "allowedPrincipals": None}),
            ("broken-allowlist", "approval", "suspended", None, {**approved, "allowedPrincipals": [reviewer, ""]}),
            ("oversized-marker", "approval", "suspended", None, {**approved, "prompt": "x" * (2 * 1024 * 1024)}),
            ("public-review", "approval", "suspended", None, {k: v for k, v in approved.items()
                                                            if k != "allowedPrincipals"}),
        ]:
            db.execute("""INSERT INTO flows_runs (run_id, status, created_at_ms, state_json, waiting_reason, waiting_token,
                waiting_request, cancel_requested_at_ms) VALUES (?, ?, 1, ?, ?, ?, ?, ?)""",
                       (run, status, compact({"flowName": flow}), reason, token(run),
                        compact(marker) if marker is not None else None, cancellation))
        db.execute("""CREATE TRIGGER refuse_approval_journal BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'receipt' AND NEW.event_type = 'flows.engine.deferred-completed'
            BEGIN SELECT RAISE(ABORT, 'test rollback'); END""")

    assert command(["deferred", "signal", "--state", filename, "--json"],
                   {"token": token("race"), "value": 999}) == {"_tag": "NotWaiting"}
    for run in ("missing", "event", "cancelled", "closed"):
        assert send(run, True) == {"_tag": "NotWaiting"}
    assert send("race", True, address=token("race", addressed_flow="unrelated")) == {"_tag": "NotWaiting"}
    assert send("race", True, address=token("race", addressed_name=f"WaitFor/{question}#2")) == {"_tag": "NotWaiting"}
    for invalid in ("WaitFor/plain", f"WaitFor/{question}#01", f"WaitFor/{question}#0",
                    f"WaitFor/{question}#1e0", f"WaitFor/{question}#9007199254740992",
                    "Other/release#1", "WaitFor/release#+1", "WaitFor/release#1\n"):
        send("race", True, address=token("race", addressed_name=invalid), error="token_invalid")
    for malformed in ("corrupt", "missing-marker", "null-allowlist", "broken-allowlist", "oversized-marker"):
        send(malformed, True, error="question_invalid")
        assert get(malformed) is None
    assert send("not-authorized", True, principal="Release-Reviewer") == {"_tag": "Forbidden"}
    assert get("not-authorized") is None
    with sqlite3.connect(filename) as writer:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE flows_runs SET waiting_request = ? WHERE run_id = 'revoked'",
                       (compact({**approved, "allowedPrincipals": ["different-operator"]}),))
        process = subprocess.Popen([binary, "human-task", "answer", "--state", filename,
                                    "--principal", reviewer, "--json"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        process.stdin.write(compact({"token": token("revoked"), "value": True}).encode())
        process.stdin.close()
        process.stdin = None
        time.sleep(0.1)
        assert process.poll() is None
        writer.commit()
    output, error = process.communicate(timeout=20)
    assert process.returncode == 0 and not error and json.loads(output) == {"_tag": "Forbidden"}, (output, error)
    assert get("revoked") is None
    assert send("public-review", True, principal="another-local-operator") == {"_tag": "Completed"}
    assert send("race", "x" * 131071)["_tag"] == "InvalidAnswer"
    send("receipt", False, error="persistence_failed")
    assert get("receipt") is None
    with sqlite3.connect(filename) as db:
        assert db.execute("SELECT count(*) FROM flows_journal_events WHERE run_id = 'receipt'").fetchone() == (0,)
        db.execute("DROP TRIGGER refuse_approval_journal")
    assert send("receipt", False) == {"_tag": "Completed"}
    assert get("receipt")["exit"]["value"] is False

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda candidate: send("race", {"candidate": candidate, "private": "answer"}),
                                range(9)))
    tags = [reply["_tag"] for reply in results]
    assert tags.count("Completed") == 1 and tags.count("Existing") == 8
    assert all(set(reply) == {"_tag"} for reply in results)
    saved = get("race")
    assert saved["exit"]["value"] == {"candidate": tags.index("Completed"), "private": "answer"}
    assert send("race", True, principal="stranger") == {"_tag": "Forbidden"}
    with sqlite3.connect(filename) as db:
        exit_json, consumed = db.execute("""SELECT exit_json, consumed_at_ms FROM flows_deferred_completions
            WHERE execution_id = 'race'""").fetchone()
        events = db.execute("""SELECT payload_json FROM flows_journal_events
            WHERE run_id = 'race' AND event_type = 'flows.engine.deferred-completed'""").fetchall()
        assert consumed is None and len(events) == 1
        projected = json.loads(events[0][0])
        assert projected["exitDigest"] == hashlib.sha256(exit_json.encode()).hexdigest()
        assert "answer" not in events[0][0] and "private" not in events[0][0]
        db.execute("UPDATE flows_runs SET waiting_token = ? WHERE run_id = 'race'",
                   (token("race", addressed_name=f"WaitFor/{question}#2"),))
    assert send("race", True) == {"_tag": "NotWaiting"}
    assert get("race") == saved

print("HumanTask approval delivery passed authorization, first-writer replay, token matching and journal rollback.")
