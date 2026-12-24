"""Capture one durable pre-image before a compensable attempt starts its body."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
jj = Path(sys.argv[2]).resolve()
run = "pre-image"
owner = {"hostId": "fixture", "pid": 27, "nonce": "owner"}
admission = {"owner": owner, "sourceId": "pre-image-fixture", "lineageId": "fixture-lineage", "tier": "compensable"}


def command(args, body=None, error=None):
    result = subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                            capture_output=True, timeout=25)
    if error:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-pre-image-") as scratch:
    root = Path(scratch).resolve()
    workspace = root / "workspace"
    other = root / "other"
    config = root / "config"
    config.mkdir()
    env = {"HOME": str(config), "XDG_CONFIG_HOME": str(config), "JJ_CONFIG": "/dev/null"}
    for repo in (workspace, other):
        status = subprocess.run([jj, '--config=user.name="Fixture"', '--config=user.email="fixture@example.test"',
                                 "git", "init", "--no-colocate", repo], env=env, capture_output=True, timeout=10)
        assert status.returncode == 0, status
    path = workspace / "work.txt"
    path.write_text("before the action\n")
    database = root / "state.sqlite"
    command(["database", "migrate", "--state", database, "--json"])
    command(["database", "migrate", "--state", database, "--json", "--time-travel"])
    command(["runs", "create", run, "--state", database, "--json"], {})
    assert command(["runs", "claim-and-own", run, "--state", database, "--json"], {
        "owner": owner, "expected": {"status": "pending", "owner": None, "heartbeatAtMs": None}, "nowMs": 10,
    }) == {"_tag": "Activated"}

    def attempt_args(verb, key, *extra):
        return ["attempts", verb, run, "--step", key, "--attempt", "1", "--state", database, "--json", *extra]

    def start(label):
        key = sha256(label.encode()).hexdigest()
        assert command(attempt_args("admit", key), admission)["_tag"] == "Started"
        return key

    def capture(key, repo=workspace, *, request=admission, error=None):
        return command(attempt_args("capture-pre-image", key, "--repo", repo, "--jj", jj), request, error)

    def row(key):
        return command(attempt_args("get", key))["attempt"]

    key = start("first")
    with ThreadPoolExecutor(max_workers=2) as pool:
        captured = list(pool.map(lambda _: capture(key), range(2)))
    first = next(receipt for receipt in captured if not receipt["reused"])
    assert [receipt for receipt in captured if receipt["reused"]] == [{**first, "reused": True}]
    pointer = first["pointer"]
    assert row(key)["meta"] == {"tier": "compensable", "admittedBy": owner, "snapshotId": pointer["commitId"],
                                "snapshotOperationId": pointer["operationId"], "snapshotWorkspace": str(workspace)}
    with closing(sqlite3.connect(database)) as peer:
        assert peer.execute("""SELECT count(*) FROM flows_journal_events
            WHERE event_type='flows.engine.snapshot-identified'""").fetchone() == (1,)
        fact = peer.execute("SELECT payload_json,meta_json FROM flows_journal_events WHERE run_id=? AND seq=?",
                            (run, first["seq"])).fetchone()
    assert json.loads(fact[0]) == {"version": 1, "runId": run, "stepKeyDigest": key, "attempt": 1,
                                   "snapshotId": pointer["commitId"], "operationId": pointer["operationId"]}
    assert json.loads(fact[1]) == {"lineageId": admission["lineageId"]}
    path.write_text("after an edit\n")
    assert capture(key) == {**first, "reused": True} and path.read_text() == "after an edit\n"
    capture(key, other, error="invalid_evidence")
    capture(key, request={**admission, "owner": {**owner, "nonce": "foreign"}}, error="fence_lost")

    failed = start("rollback")
    with closing(sqlite3.connect(database)) as peer:
        peer.executescript("""CREATE TRIGGER reject_snapshot_event BEFORE INSERT ON flows_journal_events
            WHEN NEW.event_type='flows.engine.snapshot-identified'
            BEGIN SELECT RAISE(ABORT,'snapshot publication refused'); END;""")
    capture(failed, error="persistence_failed")
    assert "snapshotId" not in row(failed)["meta"]
    with closing(sqlite3.connect(database)) as peer:
        peer.execute("DROP TRIGGER reject_snapshot_event")
        peer.commit()

    racing = start("owner-race")
    ready = root / "read-complete"
    release = root / "release-capture"
    wrapper = root / "pause-jj"
    wrapper.write_text(f"""#!{sys.executable}
import os, sys, time
from pathlib import Path
if any(arg.startswith('--at-op=') for arg in sys.argv[1:]):
    Path({str(ready)!r}).touch()
    deadline = time.monotonic() + 10
    while not Path({str(release)!r}).exists():
        assert time.monotonic() < deadline
        time.sleep(0.02)
os.execv({str(jj)!r}, [{str(jj)!r}, *sys.argv[1:]])
""")
    wrapper.chmod(0o700)
    with subprocess.Popen([binary, *attempt_args("capture-pre-image", racing, "--repo", workspace, "--jj", wrapper)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as pending:
        try:
            pending.stdin.write(json.dumps(admission).encode())
            pending.stdin.close()
            pending.stdin = None
            limit = time.monotonic() + 8
            while not ready.exists() and pending.poll() is None and time.monotonic() < limit:
                time.sleep(0.02)
            assert ready.exists() and pending.poll() is None
            with closing(sqlite3.connect(database)) as peer:
                peer.execute("UPDATE flows_consensus_leases SET owner_nonce = 'new owner' WHERE run_id=?", (run,))
                peer.commit()
            release.touch()
            stdout, stderr = pending.communicate(timeout=12)
            assert pending.returncode == 1 and not stdout and json.loads(stderr) == "fence_lost"
        finally:
            release.touch()
            if pending.poll() is None:
                pending.kill()
    assert "snapshotId" not in row(racing)["meta"]
    with closing(sqlite3.connect(database)) as peer:
        peer.execute("UPDATE flows_consensus_leases SET owner_nonce=? WHERE run_id=?", (owner["nonce"], run))
        peer.commit()
    assert command(attempt_args("settle", key), {"admission": admission, "outcome": None})["_tag"] == "Settled"
    capture(key, error="state_changed")
    assert command(["time-travel", "project-snapshots", "--state", database, "--json"], {"runId": run}) == {"anchors": 1}
    anchor = command(["time-travel", "snapshot-at", "--state", database, "--json"],
                     {"runId": run, "frame": {"lineageId": admission["lineageId"], "seq": first["seq"]}})
    assert anchor["changeId"] == pointer["commitId"] and anchor["operationId"] == pointer["operationId"]
    command(["jj", "restore", "--repo", workspace, "--jj", jj, anchor["changeId"]])
    assert path.read_text() == "before the action\n"

print("Compensable attempt pre-images replayed durably and preserved the owner fence and transactional journal evidence.")
