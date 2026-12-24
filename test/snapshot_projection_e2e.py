"""Project real Jujutsu pointers from the fenced journal into durable frame anchors."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
jj = Path(sys.argv[2]).resolve()
owner = {"hostId": "fixture", "pid": 27, "nonce": "owner"}
snapshot = "flows.engine.snapshot-identified"
plan = "flows.engine.plan-recorded"
subgraph = "flows.engine.subgraph-appended"


def command(args, value=None, error=None):
    result = subprocess.run([binary, *args], input=None if value is None else json.dumps(value).encode(),
                            capture_output=True, timeout=25)
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-project-snapshots-") as directory:
    root = Path(directory).resolve()
    workspace = root / "repo"
    workspace.mkdir()
    config = root / "config"
    config.mkdir()
    prepared = subprocess.run([jj, '--config=user.name="Fixture"', '--config=user.email="fixture@example.test"',
                               "git", "init", "--no-colocate"], cwd=workspace,
                              env={"HOME": str(config), "XDG_CONFIG_HOME": str(config), "JJ_CONFIG": "/dev/null"},
                              capture_output=True, timeout=15)
    assert prepared.returncode == 0, prepared
    (workspace / "work.txt").write_text("version available from the anchor\n")
    stored = command(["jj", "snapshot", "--repo", workspace, "--jj", jj])
    db = root / "state.sqlite"
    command(["database", "migrate", "--state", db, "--json"])
    command(["database", "migrate", "--state", db, "--json", "--time-travel"])

    def new_run(run):
        with closing(sqlite3.connect(db)) as peer:
            peer.execute("""INSERT INTO flows_consensus_leases
                (run_id, owner_host_id, owner_pid, owner_nonce, granted_at_ms, heartbeat_at_ms)
                VALUES (?, ?, ?, ?, 10, 10)""", (run, *owner.values()))
            peer.commit()

    def emit(run, name, body, lane):
        event = {"sourceId": "fixture-operator", "eventType": name, "payload": body, "meta": {"lineageId": lane}}
        return command(["journal", "append", run, "--state", db, "--json"], {"owner": owner, "event": event})["seq"]

    def project(run, error=None, **options):
        return command(["time-travel", "project-snapshots", "--state", db, "--json"],
                       {"runId": run, "pageSize": 1, **options}, error)

    def anchors(run):
        with closing(sqlite3.connect(db)) as peer:
            return peer.execute("""SELECT lineage_id,seq,change_id,operation_id,plan_digest
                FROM flows_time_travel_snapshots WHERE run_id=? ORDER BY seq""", (run,)).fetchall()

    new_run("history")
    assert emit("history", snapshot, {"carried": True}, "right") == 0
    emit("history", plan, {"digest": "original"}, "left")
    first = emit("history", snapshot, {"snapshotId": stored["commitId"], "operationId": stored["operationId"]}, "left")
    emit("history", subgraph, {"digest": "extended-plan"}, "left")
    second = emit("history", snapshot, {"snapshotId": "alternate", "operationId": "alternate-op"}, "right")
    third = emit("history", snapshot, {"carried": True}, "left")
    emit("history", plan, {}, "left")
    fourth = emit("history", snapshot, {"snapshotId": "new-pointer"}, "left")
    fifth = emit("history", snapshot, {"carried": True, "operationId": "must-not-replace"}, "right")
    assert project("history", upTo=second) == {"anchors": 2}
    assert anchors("history") == [("left", first, stored["commitId"], stored["operationId"], "original"),
                                   ("right", second, "alternate", "alternate-op", None)]
    assert project("history", upTo=first) == {"anchors": 0}
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(reply["anchors"] for reply in pool.map(project, ["history", "history"])) == [0, 3]
    assert anchors("history")[-3:] == [
        ("left", third, stored["commitId"], stored["operationId"], "extended-plan"),
        ("left", fourth, "new-pointer", None, "extended-plan"),
        ("right", fifth, "alternate", "alternate-op", None),
    ]
    assert project("history") == {"anchors": 0}
    anchor = command(["time-travel", "snapshot-at", "--state", db, "--json"],
                     {"runId": "history", "frame": {"lineageId": "left", "seq": third}})
    (workspace / "work.txt").write_text("intervening edit\n")
    assert command(["jj", "restore", "--repo", workspace, "--jj", jj, anchor["changeId"]]) is True
    assert (workspace / "work.txt").read_text() == "version available from the anchor\n"

    new_run("corrupt")
    emit("corrupt", snapshot, {"snapshotId": "valid"}, "main")
    emit("corrupt", snapshot, {"version": 2, "snapshotId": "unreadable"}, "main")
    project("corrupt", error="invalid_evidence")
    assert anchors("corrupt") == []

    new_run("budget")
    emit("budget", snapshot, {"snapshotId": "first"}, "main")
    emit("budget", snapshot, {"snapshotId": "second"}, "main")
    project("budget", maxEntries=1, error="resource_limit")
    assert anchors("budget") == []
    with closing(sqlite3.connect(db)) as peer:
        peer.executescript("""CREATE TRIGGER rejected_anchor BEFORE INSERT ON flows_time_travel_snapshots
                            WHEN NEW.run_id='budget' AND NEW.seq=1
                            BEGIN SELECT RAISE(ABORT, 'simulated late write failure'); END;""")
    project("budget", error="persistence_failed")
    assert anchors("budget") == []
    with closing(sqlite3.connect(db)) as peer:
        peer.execute("DROP TRIGGER rejected_anchor")
        peer.commit()
    assert project("budget") == {"anchors": 2}

print("Snapshot projection restored recorded bytes and preserved lineage isolation, idempotency, and transactional rollback.")
