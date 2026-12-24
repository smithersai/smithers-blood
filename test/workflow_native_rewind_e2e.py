"""Archive a paused Blood run, then resume it through the normal worker."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()


def call(args, body=None, *, error=None):
    result = subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                            timeout=30, capture_output=True)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def step(name, action, value, deps=()):
    return {"node": {"id": name, "kind": "step", "dependsOn": list(deps), "priority": 0},
            "action": action, "input": value}


with tempfile.TemporaryDirectory(prefix="blood-native-rewind-") as directory:
    home = Path(directory)
    path = home / "engine.sqlite"
    observations = home / "observations"
    observations.mkdir()
    call(["database", "migrate", "--state", path, "--json", "--time-travel"])
    runner = ["workflow-example", path, observations]

    def history(name, verb, data=None, **options):
        return call(["time-travel", verb, "--state", path, "--json"], {"runId": name, **(data or {})}, **options)

    def pause(run, second):
        request = {"runId": run, "hostId": "rewind-test", "definition": {"name": "NativeRewind", "steps": [
            step("first", "count-lines", "once\nagain"), step("later", second, None, ("first",)),
        ]}}
        proc = subprocess.Popen([binary, *runner, "--pause"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        try:
            proc.stdin.write(json.dumps(request).encode())
            proc.stdin.close()
            proc.stdin = None
            stop = time.monotonic() + 15
            while time.monotonic() < stop and not (observations / f"{proc.pid}-1-{second}").is_file():
                if proc.poll() is not None:
                    raise AssertionError(proc.communicate())
                time.sleep(0.01)
            assert (observations / f"{proc.pid}-1-{second}").is_file()
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
        with sqlite3.connect(path) as sql:
            owner = sql.execute("SELECT owner_host_id,owner_pid,owner_nonce FROM flows_runs WHERE run_id=?", (run,)).fetchone()
            seq, key = sql.execute("""SELECT seq,json_extract(payload_json,'$.stepKeyDigest') FROM flows_journal_events
              WHERE run_id=? AND event_type='flows.engine.attempt-finished'""", (run,)).fetchone()
            tail = sql.execute("SELECT MAX(seq) FROM flows_journal_events WHERE run_id=?", (run,)).fetchone()[0]
        assert owner[1] == proc.pid and tail > seq
        return request, dict(zip(["hostId", "pid", "nonce"], owner, strict=True)), seq, key, tail

    request, owner, cut, kept, tail = pause("rewound-native", "summarize")
    run = request["runId"]
    frame = {"lineageId": run, "seq": cut}
    history(run, "rewind-workflow", {"auditId": "owned-rewind", "frame": frame,
        "expected": {"generation": 0, "tail": tail}}, error="busy")
    assert history(run, "archive-and-truncate", {"owner": owner, "frame": frame}) == {
        "archived": tail - cut, "orphaned": []}
    assert history(run, "archived-at", {"seq": tail, "generation": 0}) is True
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT step_key_digest,state FROM flows_attempts WHERE run_id=?", (run,)).fetchall() == [
            (kept, "succeeded")]
        assert sql.execute("SELECT generation,after_seq FROM flows_journal_generations WHERE run_id=?", (run,)).fetchone() == (
            1, cut)
    released = call(["runs", "transition-owned", run, "--state", path, "--json"],
                    {"owner": owner, "toStatus": "suspended", "abandonedWait": "released"})
    assert released == {"_tag": "Transitioned"}
    counts = len(list(observations.glob("*-count-lines"))), len(list(observations.glob("*-summarize")))
    recomputed = call(runner, request)
    assert recomputed == {"status": "completed", "outputs": [
        {"id": "first", "value": 2}, {"id": "later", "value": [{"id": "first", "value": 2}]}]}
    assert len(list(observations.glob("*-count-lines"))) == counts[0]
    assert len(list(observations.glob("*-summarize"))) == counts[1] + 1
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT MAX(seq) FROM flows_journal_events WHERE run_id=?", (run,)).fetchone()[0] > cut

    request, owner, cut, _, tail = pause("irreversible-native", "publish-summary")
    run = request["runId"]
    history(run, "archive-and-truncate", {"owner": owner, "frame": {"lineageId": run, "seq": cut}},
            error="already_crossed")
    assert history(run, "archived-at", {"seq": tail, "generation": 0}) is False
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT MAX(seq) FROM flows_journal_events WHERE run_id=?", (run,)).fetchone()[0] == tail

print("Rewound a killed native workflow and resumed its safe action history. Verified refusal across an irreversible attempt.")
