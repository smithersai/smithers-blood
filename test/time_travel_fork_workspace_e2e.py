"""Exercise Blood's provision, commit, and abandoned-lane cleanup with Jujutsu."""

import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
jj = Path(sys.argv[2] if len(sys.argv) > 2 else shutil.which("jj")).resolve()


def command(args, data=None, *, error=None):
    result = subprocess.run(args, input=None if data is None else json.dumps(data).encode(),
                            capture_output=True, timeout=35)
    if error is not None:
        assert result.returncode == 1 and not result.stdout, result
        actual = json.loads(result.stderr)
        assert actual["error"] == error, result
        return actual
    assert result.returncode == 0, result
    return result.stdout


def workspace_name(run):
    raw = run.encode("utf-16-le")
    units = [int.from_bytes(raw[index:index + 2], "little") for index in range(0, len(raw), 2)]
    value = 0x811C9DC5
    for unit in units:
        value = ((value ^ unit) * 0x01000193) & 0xFFFFFFFF
    name = re.sub(r"[^A-Za-z0-9._-]", "-", "".join(chr(unit) for unit in units[:64]))
    return f"smithers-fork-{name}-{value:08x}"


def wait_for(path, proc=None):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if path.exists():
            return
        if proc is not None and proc.poll() is not None:
            raise AssertionError(proc.communicate())
        time.sleep(0.02)
    raise AssertionError(f"did not observe {path.name}")


with tempfile.TemporaryDirectory(prefix="blood-jj-fork-") as tmp:
    directory = Path(tmp).resolve()
    repository = directory / "repo with space"
    root = directory / "lanes"
    root.mkdir(mode=0o700)
    state = directory / "engine.sqlite"
    parent = "parent:雪🚀"
    payload = {"version": 1, "flowName": "WorkspaceFixture", "payload": None}

    def repo(args, path=repository):
        return command([jj, "--no-pager", "--color=never", "-R", path, *args]).decode()

    def names():
        return repo(["--ignore-working-copy", "workspace", "list", "-T", 'name ++ "\\n"']).splitlines()

    def native_args(verb, executable=jj, target=root):
        return [binary, "time-travel", verb, "--state", state, "--json", "--repository", repository,
                "--workspace-root", target, "--jj", executable]

    def native(verb, data, *, error=None, target=root):
        result = command(native_args(verb, target=target), data, error=error)
        return result if error is not None else json.loads(result)

    def fork(seq=1, **fields):
        return {"runId": parent, "frame": {"lineageId": "ref", "seq": seq}, **fields}

    command([jj, "git", "init", "--no-colocate", repository])
    source = repository / "sample.txt"
    source.write_text("workspace bytes at the frame\n")
    revision = repo(["log", "-r", "@", "--no-graph", "-T", "commit_id"]).strip()
    source.write_text("new source bytes\n")
    latest = repo(["log", "-r", "@", "--no-graph", "-T", "commit_id"]).strip()
    assert revision != latest
    command([binary, "database", "migrate", "--state", state, "--json", "--time-travel"])
    with sqlite3.connect(state) as sql:
        sql.execute("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'completed',0,?)",
                    (parent, json.dumps(payload)))
        sql.execute("""INSERT INTO flows_journal_events
          (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
          VALUES (?,1,'source:decision:1','seed',0,0,'flows.engine.run-decision',?,'{"lineageId":"ref"}')""",
                    (parent, json.dumps({"state": payload})))
        sql.execute("""INSERT INTO flows_journal_events
          (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
          VALUES (?,2,'boundary','seed',1,0,'flows.time-travel.effect-boundary',?,'{"lineageId":"ref"}')""",
                    (parent, json.dumps({"version": 1, "effect": {
                        "id": "warning-effect", "kind": "workspace/write", "runId": parent, "lineageId": "ref",
                        "tier": "compensable", "status": "succeeded"}})))
        sql.execute("""INSERT INTO flows_journal_events
          (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
          VALUES (?,0,'source:snapshot:0','snapshot-producer',0,0,'flows.engine.snapshot-identified',?,'{"lineageId":"ref"}')""",
                    (parent, json.dumps({"version": 2, "snapshotId": revision})))

    assert native("provision-fork", fork(999), error="not_found") == {"error": "not_found"}
    assert native("provision-fork", fork(), error="decode_failed") == {"error": "decode_failed"}
    with sqlite3.connect(state) as sql:
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_fork_intents").fetchone() == (0,)
        sql.execute("UPDATE flows_journal_events SET payload_json=? WHERE run_id=? AND seq=0",
                    (json.dumps({"version": 1, "snapshotId": revision}), parent))
    opened = native("provision-fork", fork())
    child = f"{parent}:fork:1:1"
    assert opened["runId"] == child
    lane = workspace_name(child)
    assert opened["workspace"] == {"name": lane, "path": str(root / lane)}
    assert (root / lane / "sample.txt").read_text() == "workspace bytes at the frame\n"
    assert source.read_text() == "new source bytes\n"
    assert repo(["--ignore-working-copy", "log", "-r", "@", "--no-graph", "-T", "commit_id"]).strip() == latest
    assert lane in names()
    assert len(opened["warnings"]) == 1 and "warning-effect" in opened["warnings"][0]
    with sqlite3.connect(state) as sql:
        assert sql.execute("""SELECT run_id,seq,change_id FROM flows_time_travel_snapshots
            WHERE run_id IN (?,?) ORDER BY run_id""", (parent, child)).fetchall() == [(parent, 0, revision), (child, 0, revision)]

    refused = f"{parent}:fork:1:2"
    with sqlite3.connect(state) as sql:
        sql.execute("""CREATE TRIGGER refuse_workspace_fork BEFORE INSERT ON flows_journal_events
          WHEN NEW.event_type='flows.time-travel.fork-created'
          BEGIN SELECT RAISE(ABORT,'test: injected fork marker failure'); END""")
    assert native("provision-fork", fork(), error="persistence_failed") == {"error": "persistence_failed"}
    assert workspace_name(refused) not in names()
    assert not (root / workspace_name(refused)).exists()
    with sqlite3.connect(state) as sql:
        assert sql.execute("SELECT run_id FROM flows_runs WHERE run_id=?", (refused,)).fetchone() is None
        sql.execute("DROP TRIGGER refuse_workspace_fork")

    # Stop the real native coordinator while it is waiting for a jj child that
    # has already restored the lane. Its reserved ID and workspace must survive
    # the interrupted process long enough for the sweeper to recover them.
    ready = directory / "restore-ready"
    release = directory / "restore-release"
    completed = directory / "restore-done"
    wrapper = directory / "pause-after-restore"
    wrapper.write_text(f"""#!{sys.executable}
import os, pathlib, subprocess, sys, time
jj = {str(jj)!r}
args = sys.argv[1:]
if not any(arg == 'restore' for arg in args):
    os.execv(jj, [jj, *args])
status = subprocess.run([jj, *args], check=False).returncode
if status:
    sys.exit(status)
pathlib.Path({str(ready)!r}).touch()
for _ in range(500):
    if pathlib.Path({str(release)!r}).exists():
        break
    time.sleep(0.02)
pathlib.Path({str(completed)!r}).touch()
""")
    wrapper.chmod(0o700)
    job = subprocess.Popen(native_args("provision-fork", executable=wrapper), stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        job.stdin.write(json.dumps(fork()).encode())
        job.stdin.close()
        job.stdin = None
        wait_for(ready, job)
        job.kill()
        job.wait(timeout=5)
    finally:
        release.touch()
        if job.poll() is None:
            job.kill()
            job.wait(timeout=5)
    wait_for(completed)
    abandoned = f"{parent}:fork:1:3"
    orphan = workspace_name(abandoned)
    assert orphan in names() and (root / orphan / "sample.txt").is_file()
    with sqlite3.connect(state) as sql:
        assert sql.execute("SELECT run_id FROM flows_runs WHERE run_id=?", (abandoned,)).fetchone() is None
        assert sql.execute("SELECT child_run_id FROM flows_time_travel_fork_intents WHERE child_run_id=?",
                           (abandoned,)).fetchone() == (abandoned,)

    # An unrelated directory arriving at a reserved name has no ownership
    # marker. Reclaiming the reservation must leave the unrelated data alone.
    foreign = f"{parent}:fork:1:4"
    foreign_path = root / workspace_name(foreign)
    foreign_path.mkdir()
    (foreign_path / "keep.txt").write_text("unrelated")
    conflict = native("provision-fork", fork(), error="workspace_failed")
    assert conflict == {"error": "workspace_failed", "runId": foreign, "detail": "occupied"}
    outcome = native("reap-fork-lanes", {"staleBeforeMs": 9007199254740991})
    assert set(outcome["forgotten"]) == {abandoned, refused} and outcome["retry"] == [foreign]
    assert orphan not in names() and not (root / orphan).exists()
    assert lane in names() and (root / lane / "sample.txt").is_file()
    assert (foreign_path / "keep.txt").read_text() == "unrelated"
    assert native("reap-fork-lanes", {"staleBeforeMs": 9007199254740991}) == {"forgotten": [], "retry": [foreign]}
    invalid_root = directory / "unsafe-parent"
    invalid_root.mkdir(mode=0o755)
    error = native("provision-fork", fork(), error="workspace_failed", target=invalid_root)
    assert error["detail"] == "invalid_config"

    # An operator refreshes the anchor while the provisional lane is opening.
    # Publication must reject the obsolete workspace and forget only that lane.
    for marker in (ready, release, completed):
        marker.unlink()
    before = set(names())
    with subprocess.Popen(native_args("provision-fork", executable=wrapper), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as job:
        try:
            job.stdin.write(json.dumps(fork()).encode())
            job.stdin.close()
            job.stdin = None
            wait_for(ready, job)
            provisional = set(names()) - before
            assert len(provisional) == 1
            command([binary, "time-travel", "record-snapshots", "--state", state, "--json"],
                    [{"runId": parent, "frame": {"lineageId": "ref", "seq": 0}, "changeId": latest}])
            release.touch()
            stdout, stderr = job.communicate(timeout=15)
            assert job.returncode == 1 and not stdout and json.loads(stderr) == {"error": "fence_lost"}
        finally:
            release.touch()
            if job.poll() is None:
                job.kill()
    assert set(names()) == before and not (root / provisional.pop()).exists()

print("Verified a real pinned Jujutsu checkout, refused commit cleanup, hard-kill recovery and foreign workspace protection.")
