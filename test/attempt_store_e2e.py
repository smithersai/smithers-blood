"""Exercise the native attempt lifecycle and ordered replay on the pinned SQLite schema."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
from random import Random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
run = "fixture-run-🚀"
owner = {"hostId": "host-雪", "pid": 13, "nonce": "fixture-claim"}
stale = {**owner, "nonce": "stale-fixture"}
seed = 65927


def invoke(family, verb, run_id, *, args=(), body=None, code=None):
    request = subprocess.run(
        [binary, family, verb, run_id, "--state", database, "--json", *args],
        input=json.dumps(body, ensure_ascii=False).encode() if body is not None else b"",
        capture_output=True, timeout=20,
    )
    if code:
        assert request.returncode == 1 and not request.stdout, request
        assert json.loads(request.stderr)["error"] == code, request
        return None
    assert request.returncode == 0 and not request.stderr, request
    return json.loads(request.stdout)


def attempt(verb, step="compile", number=0, *, run_id=run, args=(), body=None, code=None):
    return invoke("attempts", verb, run_id, args=("--step", step, "--attempt", str(number), *args), body=body, code=code)


with tempfile.TemporaryDirectory(prefix="smithers-attempts-") as directory:
    database = Path(directory).resolve() / "engine.sqlite"
    with closing(sqlite3.connect(database)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_consensus_v6.sql", "journal_writer.sql"):
            peer.executescript((fixtures / fixture).read_text())
        peer.execute("PRAGMA journal_mode=WAL")
        invoke("runs", "create", run, body={})
        created = {"owner": owner, "state": "running", "startedAtMs": 11,
                   "checkpoint": {"todo": [2, 3]}, "meta": {"label": "fixture", "zero": -0.0}}
        assert attempt("put", run_id="missing", body=created) == {"_tag": "RunNotFound"}
        assert attempt("put", body=created) == {"_tag": "FenceLost"}
        assert attempt("get") == {"attempt": None}
        expected = {"status": "pending", "owner": None, "heartbeatAtMs": None}
        grant = invoke("runs", "claim", run, body={"claimant": owner, "expected": expected, "nowMs": 12})
        assert grant == {"_tag": "Claimed", "claimedAtMs": 12}
        assert invoke("runs", "activate", run, body={"claimant": owner, "expected": expected, "claimedAtMs": 12}) == {
            "_tag": "Activated",
        }
        assert attempt("heartbeat", body={"owner": stale, "nowMs": 5}) == {"_tag": "NotFound"}
        assert attempt("put", body=created) == {"_tag": "Inserted"}
        assert attempt("put", body={**created, "meta": {"zero": 0, "label": "fixture"}}) == {"_tag": "ExistingSame"}
        assert attempt("put", body={**created, "outcome": None}) == {"_tag": "Conflict"}
        assert attempt("put", body={**created, "owner": stale}) == {"_tag": "FenceLost"}
        assert attempt("patch", body={"owner": stale, "patch": {"meta": {"bad": True}}}) == {"_tag": "FenceLost"}
        assert attempt("heartbeat", body={"owner": stale, "nowMs": 57}) == {"_tag": "FenceLost"}
        assert attempt("finish", body={"owner": stale, "state": "passed", "finishedAtMs": 57}) == {"_tag": "FenceLost"}
        attempt("put", "explicit-null-time", body={**created, "finishedAtMs": None}, code="invalid_attempt")
        assert attempt("heartbeat", body={"owner": owner, "nowMs": 58}) == {"_tag": "Updated"}
        assert attempt("heartbeat", body={"owner": owner, "nowMs": 7, "checkpoint": None}) == {"_tag": "Updated"}
        row = attempt("get")["attempt"]
        assert row["heartbeatAtMs"] == 58 and row["checkpoint"] is None and "outcome" not in row
        assert peer.execute("SELECT checkpoint_json, outcome_json FROM flows_attempts").fetchone() == ("null", None)
        peer.execute("UPDATE flows_attempts SET outcome_json = '123' WHERE step_key_digest = 'compile'")
        assert attempt("get")["attempt"] == row
        attempt("heartbeat", body={"owner": owner, "nowMs": 60}, code="persistence_failed")
        peer.rollback()
        before_first = invoke("attempts", "list", run, args=("--after-step", "compile", "--after-attempt", "-1", "--limit", "1"))
        assert before_first == {"attempts": [row], "hasMore": False}
        invoke("attempts", "list", run, args=("--after-step", "compile", "--after-attempt", "-9007199254740992"),
               code="invalid_attempt")
        attempt("heartbeat", body={"owner": owner, "nowMs": 60, "checkpoint": "three"},
                args=("--checkpoint-bytes", "6"), code="invalid_attempt")
        attempt("heartbeat", body={"owner": owner, "nowMs": 60, "checkpoint": 1e20},
                args=("--checkpoint-bytes", "20"), code="invalid_attempt")
        attempt("finish", body={"owner": owner, "state": "running", "finishedAtMs": 81}, code="invalid_attempt")
        attempt("finish", body={"owner": owner, "state": "passed", "finishedAtMs": 81, "checkpoint": None},
                code="invalid_attempt")
        attempt("patch", body={"owner": owner, "patch": {"state": "passed"}}, code="invalid_attempt")
        assert attempt("get")["attempt"] == row
        assert attempt("finish", body={"owner": owner, "state": "failed", "finishedAtMs": 81, "error": None}) == {"_tag": "Finished"}
        assert attempt("put", args=("--put-mode", "upsert"), body=created) == {"_tag": "Conflict"}
        assert attempt("finish", body={"owner": owner, "state": "passed", "finishedAtMs": 90}) == {"_tag": "StateChanged"}
        assert attempt("heartbeat", body={"owner": owner, "nowMs": 98}) == {"_tag": "StateChanged"}
        assert attempt("heartbeat", body={"owner": stale, "nowMs": 99}) == {"_tag": "FenceLost"}
        assert attempt("finish", body={"owner": stale, "state": "passed", "finishedAtMs": 99}) == {"_tag": "FenceLost"}
        assert attempt("patch", body={"owner": owner, "patch": {"outcome": [42, None]}}) == {"_tag": "Patched"}
        row = attempt("get")["attempt"]
        assert row["state"] == "failed" and row["finishedAtMs"] == 81 and row["startedAtMs"] == 11
        assert row["outcome"] == [42, None] and row["error"] is None and row["meta"] == created["meta"]

        configured = ("--put-mode", "upsert", "--in-progress", "in-flight")
        in_progress = {**created, "state": "in-flight"}
        assert attempt("put", "policy", body=in_progress, args=configured) == {"_tag": "Inserted"}
        assert attempt("put", "policy", body={**in_progress, "checkpoint": None, "meta": None}, args=configured) == {"_tag": "Upserted"}
        assert attempt("heartbeat", "policy", body={"owner": owner, "nowMs": 21}) == {"_tag": "StateChanged"}
        assert attempt("heartbeat", "policy", body={"owner": owner, "nowMs": 21}, args=("--in-progress", "in-flight")) == {"_tag": "Updated"}
        assert attempt("get", "policy")["attempt"]["meta"] is None
        attempt("put", "policy", args=("--in-progress", "running", "--in-progress", "running"), body=created, code="invalid_attempt")

        with ThreadPoolExecutor(max_workers=6) as pool:
            receipts = list(pool.map(lambda _: attempt("put", "race", body=created), range(16)))
            assert sorted(item["_tag"] for item in receipts) == ["ExistingSame"] * 15 + ["Inserted"]
            receipts = list(pool.map(lambda n: attempt("finish", "race", body={
                "owner": owner, "state": "passed", "finishedAtMs": n, "outcome": n,
            }), range(16)))
        assert sorted(item["_tag"] for item in receipts) == ["Finished"] + ["StateChanged"] * 15
        winner = attempt("get", "race")["attempt"]
        assert winner["finishedAtMs"] == winner["outcome"]

        peer.executescript("""
            CREATE TRIGGER reject_update AFTER UPDATE ON flows_attempts WHEN NEW.step_key_digest = 'race'
            BEGIN SELECT RAISE(ABORT, 'fixture denies the attempt mutation'); END;
        """)
        attempt("patch", "race", body={"owner": owner, "patch": {"outcome": 999}}, code="constraint")
        assert attempt("get", "race")["attempt"] == winner
        peer.execute("DROP TRIGGER reject_update")
        peer.executescript("""
            CREATE TRIGGER reject_insert AFTER INSERT ON flows_attempts WHEN NEW.step_key_digest = 'rollback'
            BEGIN SELECT RAISE(ABORT, 'fixture denies the attempt insert'); END;
        """)
        attempt("put", "rollback", body=created, code="constraint")
        assert attempt("get", "rollback") == {"attempt": None}
        peer.execute("DROP TRIGGER reject_insert")
        peer.commit()
        assert attempt("put", "rollback", body=created) == {"_tag": "Inserted"}
        peer.executescript("""
            CREATE TRIGGER reject_edit AFTER UPDATE ON flows_attempts WHEN NEW.step_key_digest = 'rollback'
            BEGIN SELECT RAISE(ABORT, 'fixture denies the attempt update'); END;
        """)
        unchanged = attempt("get", "rollback")
        attempt("put", "rollback", args=("--put-mode", "upsert"), body={**created, "checkpoint": None}, code="constraint")
        attempt("finish", "rollback", body={"owner": owner, "state": "passed", "finishedAtMs": 80},
                code="constraint")
        assert attempt("get", "rollback") == unchanged
        peer.execute("DROP TRIGGER reject_edit")
        rng = Random(seed)
        cases = {(rng.choice(["build", "build-🚀", "build-ﬀ", "pack", "test"]), rng.randrange(60)) for _ in range(128)}
        peer.executemany("INSERT INTO flows_attempts VALUES (?, ?, ?, 'running', 12, NULL, NULL, NULL, NULL, NULL, 'null')",
                         [(run, step, number) for step, number in cases])
        peer.commit()
        want = sorted(cases | {("compile", 0), ("policy", 0), ("race", 0), ("rollback", 0)}, key=lambda k: (k[0].encode(), k[1]))
        got = []
        after = ()
        while True:
            size = rng.randrange(1, 11)
            page = invoke("attempts", "list", run, args=("--limit", str(size), *after))
            keys = [(row["stepKeyDigest"], row["attempt"]) for row in page["attempts"]]
            assert keys == want[len(got):len(got) + size], (seed, keys, got)
            got.extend(keys)
            assert page["hasMore"] == (len(got) < len(want)), (seed, page)
            if not page["hasMore"]:
                break
            step, number = keys[-1]
            after = ("--after-step", step, "--after-attempt", str(number))
        assert got == want

        survivor_shapes = [[], [0, 1], [1, 2, 3], [2, 3, 9], [32, 33, 34], [33, 34], [9007199254740991]]
        survivor_shapes.append(list(range(1, 2049)))
        for _ in range(64):
            start = rng.randrange(41)
            stop = start + rng.randrange(10)
            survivor_shapes.append(list(range(start, stop)) + sorted(rng.sample(range(stop + 1, stop + 20), 5)))
        for index, numbers in enumerate(survivor_shapes):
            step = f"survivors-雪-{index}"
            coordinates = {num: (index + 1) * 100 + num % 13 for num in numbers}
            rows = [(run, step, num, coordinates[num]) for num in numbers]
            rng.shuffle(rows)
            peer.executemany("""
                INSERT INTO flows_attempts (run_id, step_key_digest, attempt, state, started_at_ms, meta_json)
                VALUES (?, ?, ?, 'failed', ?, '{}')
            """, rows)
            peer.commit()
            expected_survivors = None
            first = min(numbers, default=33)
            if first <= 32:
                missing = next(num for num in range(first, max(numbers) + 2) if num not in coordinates)
                expected_survivors = {
                    "earliestAttempt": first, "earliestStartedAtMs": coordinates[first], "latest": missing - 1,
                }
            reply = invoke("attempts", "survivors", run, args=("--step", step))
            assert reply == {"survivors": expected_survivors}, (seed, index, reply)
        peer.execute("UPDATE flows_attempts SET started_at_ms = 999 WHERE step_key_digest = 'survivors-雪-2' AND attempt = 1")
        assert invoke("attempts", "survivors", run, args=("--step", "survivors-雪-2"))["survivors"]["earliestStartedAtMs"] == 301
        peer.commit()
        assert invoke("attempts", "survivors", run, args=("--step", "survivors-雪-2"))["survivors"]["earliestStartedAtMs"] == 999

        snapshot = Path(directory).resolve() / "snapshot.sqlite"
        with closing(sqlite3.connect(snapshot)) as copy:
            peer.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")
        snapshot_reply = subprocess.run(
            [binary, "attempts", "get", run, "--step", "race", "--attempt", "0",
             "--state", snapshot, "--json", "--snapshot"], capture_output=True, timeout=20,
        )
        assert snapshot_reply.returncode == 0 and not snapshot_reply.stderr, snapshot_reply
        assert json.loads(snapshot_reply.stdout)["attempt"] == winner

        peer.execute("UPDATE flows_attempts SET meta_json = '1e999' WHERE step_key_digest = 'policy'")
        peer.commit()
        attempt("get", "policy", code="decode_failed")
        attempt("put", "policy", body=created, code="decode_failed")
        invoke("attempts", "list", run, args=("--after-step", "policy", "--after-attempt", "-1", "--limit", "1"),
               code="decode_failed")
        assert invoke("runs", "transition-owned", run, body={"owner": owner, "toStatus": "failed"}) == {
            "_tag": "Transitioned",
        }
        assert attempt("patch", "race", body={"owner": owner, "patch": {"meta": None}}) == {"_tag": "FenceLost"}
        assert attempt("get", "race")["attempt"] == winner

print(f"AttemptStore passed fenced writes, rollback, lifecycle contention, {len(want)} replay keys, and "
      f"{len(survivor_shapes)} survivor scans (seed {seed}).")
