"""Drive a compiled Blood workflow through a real worker crash and restart."""

import json
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).resolve().parent / "fixtures"
host = "workflow-test-host"


def node(name, action, dependencies=(), value=None, priority=0):
    return {
        "node": {"id": name, "kind": "step", "priority": priority, "dependsOn": list(dependencies)},
        "action": action,
        "input": value,
    }


def document(run_id, second="summarize"):
    return {
        "runId": run_id,
        "hostId": host,
        "definition": {
            "name": "BuildSummary",
            "steps": [
                node("input", "count-lines", value="compile\ntest\npackage"),
                node("summary", second, ("input",)),
            ],
        },
    }


def evidence(owner):
    return {"expectedOwner": owner, "checkedAtMs": time.time_ns() // 1_000_000, "kind": "same-host-pid-dead"}


def argv(db, observations, pause=False):
    return [binary, "workflow-example", db, observations] + (["--pause"] if pause else [])


def call(db, observations, request, expected=None):
    result = subprocess.run(argv(db, observations), input=json.dumps(request).encode(), capture_output=True, timeout=20)
    if expected is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr.decode().strip() == expected, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def attempts(db, run):
    with sqlite3.connect(db) as reader:
        return reader.execute(
            "SELECT state, started_at_ms, finished_at_ms, meta_json, outcome_json FROM flows_attempts "
            "WHERE run_id = ? ORDER BY state",
            (run,),
        ).fetchall()


def boundary(db, run_id):
    with sqlite3.connect(db) as reader:
        step, = reader.execute("SELECT step_key_digest FROM flows_attempts WHERE run_id = ? "
                               "AND json_extract(meta_json, '$.effectKind') IS NOT NULL", (run_id,)).fetchone()
        lifecycle = reader.execute(
            "SELECT seq, event_type, source_id, source_seq, payload_json, meta_json FROM flows_journal_events "
            "WHERE run_id = ? ORDER BY seq", (run_id,),
        ).fetchall()
    effect_id = f"{run_id}:{step}:1"
    records = []
    for seq, event_type, source, source_seq, body, metadata in lifecycle:
        if event_type != "flows.time-travel.effect-boundary":
            continue
        effect = json.loads(body)["effect"]
        phase = effect["status"]
        assert source == f"blood-workflow:effect:{effect_id}:{phase}" and source_seq == 0
        expected = {"id": effect_id, "kind": "publish-summary", "tier": "irreversible", "status": phase,
                    "runId": run_id, "lineageId": run_id, "attempt": 1,
                    "durableBoundary": True, "providerStream": False}
        if "output" in effect:
            assert phase == "succeeded"
            expected["output"] = effect["output"]
        assert json.loads(body) == {"version": 1, "effect": expected}
        assert json.loads(metadata) == {"lineageId": run_id, "timeTravel": {
            "effectId": effect_id, "kind": "publish-summary", "tier": "irreversible", "status": phase,
        }}
        records.append({**expected, "seq": seq})
    assert records
    first = records[0]["seq"]
    assert lifecycle[first - 1][1:4] == ("flows.engine.attempt-started", f"blood-workflow:attempt:{step}:1:started", 0)
    result = subprocess.run([binary, "journal", "effects", run_id, "--state", db, "--json"],
                            capture_output=True, timeout=20)
    assert result.returncode == 0 and result.stderr == b"", result
    assert json.loads(result.stdout) == records[-1:]
    return records


def start_paused(db, observations, request, action):
    proc = subprocess.Popen(argv(db, observations, True), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    proc.stdin.write(json.dumps(request).encode())
    proc.stdin.close()
    for _ in range(600):
        if list(observations.glob(f"{proc.pid}-*-{action}")):
            break
        if proc.poll() is not None:
            raise AssertionError((proc.returncode, proc.stdout.read(), proc.stderr.read(),
                                  attempts(db, request["runId"]), sorted(path.name for path in observations.iterdir())))
        time.sleep(0.025)
    else:
        proc.kill()
        proc.wait(10)
        raise AssertionError("worker did not reach the action boundary")
    with sqlite3.connect(db) as reader:
        owner = reader.execute(
            "SELECT owner_host_id, owner_pid, owner_nonce FROM flows_runs WHERE run_id = ?",
            (request["runId"],),
        ).fetchone()
    assert owner[:2] == (host, proc.pid)
    return proc, dict(zip(("hostId", "pid", "nonce"), owner))


def kill(proc):
    if proc.poll() is None:
        proc.kill()
    assert proc.wait(10) == -signal.SIGKILL
    proc.stdout.close()
    proc.stderr.close()


def lease_stamps(db, run):
    with sqlite3.connect(db) as reader:
        return reader.execute(
            "SELECT runs.heartbeat_at_ms, leases.heartbeat_at_ms FROM flows_runs runs "
            "JOIN flows_consensus_leases leases USING (run_id) WHERE run_id = ?", (run,),
        ).fetchone()


def wait_for_pulse(db, run, after, proc):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        assert proc.poll() is None
        row, lease = lease_stamps(db, run)
        assert row == lease
        if row > after:
            return row
        time.sleep(0.02)
    raise AssertionError("long action failed to renew the run and consensus lease")


def interrupt_backoff(db, observations, run, initial, expiration=None):
    step = node("download", "flaky")
    step["retry"] = {"initialMs": initial, "factor": 2, "maxMs": initial * 4, "maxAttempts": 2}
    if expiration is not None:
        step["retry"]["expirationMs"] = expiration
    request = {"runId": run, "hostId": host, "definition": {"name": "RetryBuild", "steps": [step]}}
    proc = subprocess.Popen(argv(db, observations), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    proc.stdin.write(json.dumps(request).encode())
    proc.stdin.close()
    observed = []
    deadline = time.monotonic() + 12
    try:
        while time.monotonic() < deadline:
            with sqlite3.connect(db) as reader:
                observed = reader.execute("""
                    SELECT r.status, r.owner_pid, r.owner_nonce, a.state, a.started_at_ms, a.finished_at_ms
                    FROM flows_runs AS r JOIN flows_attempts AS a USING (run_id)
                    WHERE r.run_id = ? ORDER BY a.attempt
                """, (run,)).fetchall()
            if len(observed) == 1:
                status, pid, nonce, state, started, finished = observed[0]
                if status == "running" and pid == proc.pid and state == "failed":
                    return {"hostId": host, "pid": pid, "nonce": nonce}, finished
            if proc.poll() is not None:
                raise AssertionError({"runId": run, "retryMs": initial, "expirationMs": expiration,
                                      "attemptsAndLease": observed, "exitCode": proc.returncode,
                                      "stderr": proc.stderr.read().decode()})
            time.sleep(0.01)
        raise AssertionError({"runId": run, "retryMs": initial, "expirationMs": expiration,
                              "attemptsAndLease": observed, "worker": proc.pid})
    finally:
        if proc.poll() is None:
            kill(proc)
        else:
            proc.stdout.close()
            proc.stderr.close()


with tempfile.TemporaryDirectory(prefix="blood-workflow-") as temp:
    db = Path(temp).resolve() / "engine.sqlite"
    observations = Path(temp).resolve() / "observations"
    observations.mkdir()
    with sqlite3.connect(db) as writer:
        for name in ("run_store_v1001.sql", "run_store_v1003.sql", "journal_writer.sql", "journal_consensus_v6.sql"):
            writer.executescript((fixtures / name).read_text())

    request = document("worker-crash")
    proc, owner = start_paused(db, observations, request, "summarize")
    try:
        before = attempts(db, "worker-crash")
        assert [row[0] for row in before] == ["running", "succeeded"], before
        call(db, observations, request, "busy")
        changed = document("worker-crash")
        changed["definition"]["steps"][0]["input"] = "changed"
        call(db, observations, changed, "plan_changed")
        assert not list(observations.glob("*-publish-summary"))
        original, _ = lease_stamps(db, "worker-crash")
        wait_for_pulse(db, "worker-crash", original, proc)
        # Hold the writer past SQLite's busy limit and let the next pulse recover.
        with sqlite3.connect(db) as writer:
            writer.execute("BEGIN IMMEDIATE")
            pulsed, _ = lease_stamps(db, "worker-crash")
            time.sleep(3)
            assert lease_stamps(db, "worker-crash") == (pulsed, pulsed)
        wait_for_pulse(db, "worker-crash", pulsed, proc)
    finally:
        kill(proc)

    answer = call(db, observations, {"runId": request["runId"], "hostId": host, "evidence": evidence(owner)})
    assert answer == {
        "status": "completed", "outputs": [{"id": "input", "value": 3},
                                           {"id": "summary", "value": [{"id": "input", "value": 3}]}],
    }
    assert len(list(observations.glob("*-count-lines"))) == 1
    assert len(list(observations.glob("*-summarize"))) == 2
    after = attempts(db, "worker-crash")
    assert len(after) == 2 and all(row[0] == "succeeded" for row in after), after
    assert sorted(row[1] for row in before) == sorted(row[1] for row in after)
    with sqlite3.connect(db) as reader:
        events = reader.execute(
            "SELECT event_type, count(*) FROM flows_journal_events WHERE run_id = ? GROUP BY event_type ORDER BY event_type",
            ("worker-crash",),
        ).fetchall()
    assert events == [("flows.engine.attempt-finished", 2), ("flows.engine.attempt-started", 2),
                      ("flows.engine.run-decision", 2)], events
    assert call(db, observations, request) == answer
    assert len(list(observations.glob("*-summarize"))) == 2
    call(db, observations, changed, "plan_changed")

    uncertain = document("irreversible-crash", "publish-summary")
    proc, owner = start_paused(db, observations, uncertain, "publish-summary")
    kill(proc)
    call(db, observations, {**uncertain, "evidence": evidence(owner)}, "unresolved_attempt")
    assert len(list(observations.glob("*-publish-summary"))) == 1

    failure = document("typed-failure", "fail")
    result = call(db, observations, failure)
    assert result == {
        "status": "failed", "outputs": [{"id": "input", "value": 3}], "failedStep": "summary",
        "cause": {"reasons": [{"_tag": "Fail", "error": {"_tag": "InvalidBuildInput"}}]},
    }
    assert call(db, observations, failure) == result
    assert len(list(observations.glob("*-fail"))) == 1

    cancelled = document("cancelled-workflow")
    proc, owner = start_paused(db, observations, cancelled, "summarize")
    try:
        result = subprocess.run([binary, "runs", "cancel", "cancelled-workflow", "--state", db, "--json"],
                                capture_output=True, timeout=10)
        assert result.returncode == 0, result
        assert proc.wait(12) == 0, (proc.returncode, proc.stderr.read() if proc.poll() else b"")
        result = json.loads(proc.stdout.read())
        assert proc.stderr.read() == b""
        assert result == {"status": "cancelled", "outputs": [{"id": "input", "value": 3}]}
        with sqlite3.connect(db) as reader:
            requested, receipt = reader.execute(
                "SELECT cancel_requested_at_ms, cancel_acknowledgement_json FROM flows_runs WHERE run_id = ?",
                (cancelled["runId"],),
            ).fetchone()
            assert json.loads(receipt)["owner"] == owner
            assert json.loads(receipt)["observedAtMs"] >= requested
            assert reader.execute(
                "SELECT count(*) FROM flows_journal_events WHERE run_id = ? AND event_type = 'flows.engine.attempt-finished'",
                (cancelled["runId"],),
            ).fetchone() == (1,)
        assert [row[0] for row in attempts(db, cancelled["runId"])] == ["running", "succeeded"]
    finally:
        if proc.poll() is None:
            kill(proc)
        else:
            proc.stdout.close()
            proc.stderr.close()
    assert call(db, observations, cancelled) == result


    recorded = document("effect-success-雪", "publish-external")
    receipt = call(db, observations, recorded)
    assert receipt["status"] == "completed"
    phases = boundary(db, recorded["runId"])
    assert [rec["status"] for rec in phases] == ["intended", "succeeded"]
    assert phases[-1]["output"] == receipt["outputs"][-1]["value"]
    assert call(db, observations, recorded) == receipt and boundary(db, recorded["runId"]) == phases

    outcome_unknown = document("effect-failure", "publish-failing")
    assert call(db, observations, outcome_unknown)["status"] == "failed"
    assert [rec["status"] for rec in boundary(db, outcome_unknown["runId"])] == ["intended", "unknown"]

    crashed = document("effect-crash", "publish-external")
    proc, effect_owner = start_paused(db, observations, crashed, "publish-external")
    try:
        # The handler has started. A separate connection must already see intent.
        intended = boundary(db, crashed["runId"])
        assert [rec["status"] for rec in intended] == ["intended"]
    finally:
        kill(proc)
    markers = len(list(observations.glob("*-publish-external")))
    call(db, observations, {**crashed, "evidence": evidence(effect_owner)}, "unresolved_attempt")
    assert boundary(db, crashed["runId"]) == intended
    assert len(list(observations.glob("*-publish-external"))) == markers

    cancel_effect = document("effect-cancel", "publish-external")
    proc, _ = start_paused(db, observations, cancel_effect, "publish-external")
    try:
        subprocess.run([binary, "runs", "cancel", cancel_effect["runId"], "--state", db, "--json"],
                       capture_output=True, timeout=10, check=True)
        assert proc.wait(12) == 0 and proc.stderr.read() == b""
        assert json.loads(proc.stdout.read())["status"] == "cancelled"
    finally:
        if proc.poll() is None:
            kill(proc)
        else:
            proc.stdout.close()
            proc.stderr.close()
    assert [rec["status"] for rec in boundary(db, cancel_effect["runId"])] == ["intended", "unknown"]
    assert [row[0] for row in attempts(db, cancel_effect["runId"])] == ["running", "succeeded"]

    # Force the attempt-finished insert to fail after the terminal boundary insert.
    # A durable observer must see neither the new boundary nor the new attempt state.
    atomic = document("effect-atomic", "publish-external")
    with sqlite3.connect(db) as writer:
        writer.executescript("""
            CREATE TRIGGER fail_effect_finish BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'effect-atomic' AND NEW.event_type = 'flows.engine.attempt-finished'
              AND EXISTS (SELECT 1 FROM flows_journal_events WHERE run_id = NEW.run_id
                  AND event_type = 'flows.time-travel.effect-boundary')
            BEGIN SELECT RAISE(ABORT, 'reject after crossing insert'); END
        """)
    failure = subprocess.run(argv(db, observations), input=json.dumps(atomic).encode(), capture_output=True, timeout=20)
    assert failure.returncode == 1 and failure.stderr.startswith(b"persistence_failed journal "), failure
    assert [rec["status"] for rec in boundary(db, atomic["runId"])] == ["intended"]
    assert [row[0] for row in attempts(db, atomic["runId"])] == ["running", "succeeded"]
    with sqlite3.connect(db) as writer:
        writer.executescript("""
            DROP TRIGGER fail_effect_finish;
            CREATE TRIGGER fail_effect_start BEFORE INSERT ON flows_journal_events
            WHEN NEW.run_id = 'effect-admission-atomic' AND NEW.event_type = 'flows.time-travel.effect-boundary'
            BEGIN SELECT RAISE(ABORT, 'reject the effect admission'); END
        """)
    admission = document("effect-admission-atomic", "publish-external")
    markers = len(list(observations.glob("*-publish-external")))
    failure = subprocess.run(argv(db, observations), input=json.dumps(admission).encode(), capture_output=True, timeout=20)
    assert failure.returncode == 1 and failure.stderr.startswith(b"persistence_failed journal "), failure
    assert len(list(observations.glob("*-publish-external"))) == markers
    assert [row[0] for row in attempts(db, admission["runId"])] == ["succeeded"]
    with sqlite3.connect(db) as reader:
        events = reader.execute("""SELECT event_type FROM flows_journal_events WHERE run_id=? ORDER BY seq""",
                                (admission["runId"],)).fetchall()
        assert events == [("flows.engine.run-decision",), ("flows.engine.attempt-started",),
                          ("flows.engine.attempt-finished",)], events

    diamond = {
        **document("diamond"),
        "definition": {
            "name": "Diamond",
            "steps": [
                node("publish", "publish-summary", ("first", "second"), priority=10),
                node("first", "summarize", ("input",)),
                node("second", "summarize", ("input",)),
                node("input", "count-lines", value="build\npackage"),
            ],
        },
    }
    result = call(db, observations, diamond)
    assert result["status"] == "completed" and [item["id"] for item in result["outputs"]] == [
        "input", "first", "second", "publish",
    ]
    assert len(attempts(db, "diamond")) == 4
    cycle = document("cycle")
    cycle["definition"]["steps"][0]["node"]["dependsOn"] = ["summary"]
    call(db, observations, cycle, "invalid_definition")
    with sqlite3.connect(db) as reader:
        assert reader.execute("SELECT count(*) FROM flows_runs WHERE run_id = 'cycle'").fetchone() == (0,)

    owner, failed_at = interrupt_backoff(db, observations, "restart-retry", 1800)
    retry_result = call(db, observations, {"runId": "restart-retry", "hostId": host, "evidence": evidence(owner)})
    assert retry_result == {"status": "completed", "outputs": [{"id": "download", "value": 2}]}
    history = attempts(db, "restart-retry")
    assert [row[0] for row in history] == ["failed", "succeeded"]
    assert history[1][1] >= failed_at + 1800, (history[1][1], failed_at)
    assert len(list(observations.glob("*-1-flaky"))) == 1
    assert len(list(observations.glob("*-2-flaky"))) == 1

    expiration_ms = 9000
    owner, _ = interrupt_backoff(db, observations, "expired-retry", 3500, expiration=expiration_ms)
    retry_origin = attempts(db, "expired-retry")[0][1]
    expires_at = retry_origin + expiration_ms
    while (now_ms := time.time_ns() // 1_000_000) <= expires_at:
        time.sleep((expires_at - now_ms + 1) / 1000)
    result = call(db, observations, {"runId": "expired-retry", "hostId": host, "evidence": evidence(owner)})
    assert result["status"] == "failed" and result["failedStep"] == "download"
    assert len(attempts(db, "expired-retry")) == 1
    assert len(list(observations.glob("*-2-flaky"))) == 1

    # Install a successor's exact owner tuple while the old handler is blocked.
    fenced = document("fenced-action")
    proc, _ = start_paused(db, observations, fenced, "summarize")
    try:
        with sqlite3.connect(db) as writer:
            writer.execute("BEGIN IMMEDIATE")
            original, _ = lease_stamps(db, "fenced-action")
            for table in ("flows_runs", "flows_consensus_leases"):
                writer.execute(f"UPDATE {table} SET owner_nonce = 'successor' WHERE run_id = 'fenced-action'")
        assert proc.wait(12) == 1
        assert proc.stdout.read() == b"" and proc.stderr.read() == b"fence_lost\n"
        assert lease_stamps(db, "fenced-action") == (original, original)
        assert [row[0] for row in attempts(db, "fenced-action")] == ["running", "succeeded"]
    finally:
        if proc.poll() is None:
            kill(proc)
        else:
            proc.stdout.close()
            proc.stderr.close()

print("Blood workflow passed SIGKILL recovery, durable retries, live lease renewal, fence loss, typed failure, cancellation, and atomic effect boundaries.")
