"""Rehearse an atomic rewind and worker resume in the native CLI."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def invoke(args, body=None):
    return subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                          capture_output=True, timeout=45)


def answer(result):
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def rejected(result, error):
    assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result


def step(name, action, value, deps=()):
    return {"node": {"id": name, "kind": "step", "dependsOn": list(deps), "priority": 0},
            "action": action, "input": value}


with tempfile.TemporaryDirectory(prefix="blood-idle-rewind-") as directory:
    root = Path(directory)
    path = root / "state.sqlite"
    observations = root / "observations"
    observations.mkdir()
    answer(invoke(["database", "migrate", "--state", path, "--json", "--time-travel"]))

    def travel(name, body=None):
        return invoke(["time-travel", name, "--state", path, "--json"], body)

    def query(sql, args=()):
        with sqlite3.connect(path) as db:
            return db.execute(sql, args).fetchall()

    def execute(sql, args=()):
        with sqlite3.connect(path) as db:
            db.execute(sql, args)

    def snapshot(run):
        tables = ["runs", "journal_events", "journal_dedup", "attempts", "time_travel_archive",
                  "journal_generations", "time_travel_audits"]
        with sqlite3.connect(path) as db:
            return tuple(db.execute(f"SELECT * FROM flows_{table} WHERE run_id=? ORDER BY rowid", (run,)).fetchall()
                         for table in tables)

    def complete(run, later="summarize"):
        definition = {"name": "IdleRewind", "steps": [
            step("first", "count-lines", "retained\nreceipt"), step("later", later, None, ("first",)),
        ]}
        request = {"runId": run, "hostId": "rewind-test", "definition": definition}
        result = answer(invoke(["workflow-example", path, observations], request))
        assert result["status"] == "completed"
        cut, key = query("""SELECT seq,json_extract(payload_json,'$.stepKeyDigest') FROM flows_journal_events
          WHERE run_id=? AND event_type='flows.engine.attempt-finished' ORDER BY seq LIMIT 1""", (run,))[0]
        head = answer(travel("rewind-head", {"runId": run}))
        assert head["generation"] == 0 and head["tail"] > cut
        frame = {"lineageId": run, "seq": cut}
        return request, result, key, {"runId": run, "auditId": f"audit:{run}", "frame": frame, "expected": head}

    run = "idle-source"
    workflow, expected, kept, request = complete(run)
    cut, original = request["frame"]["seq"], request["expected"]
    rejected(travel("rewind-head", {"runId": "absent"}), "not_found")
    prior = snapshot(run)
    rejected(travel("rewind-workflow", dict(request, expected={"generation": 2, "tail": original["tail"]})), "busy")
    rejected(travel("rewind-workflow", dict(request, expected={"generation": 0, "tail": original["tail"] - 1})), "busy")
    rejected(travel("rewind-workflow", dict(request, frame={"lineageId": "other", "seq": cut})), "not_found")
    assert snapshot(run) == prior

    execute("""INSERT INTO flows_consensus_leases (run_id,claim_host_id,claim_pid,claim_nonce,claimed_at_ms)
        VALUES (?,'peer',1,'fence',1)""", (run,))
    rejected(travel("rewind-workflow", request), "busy")
    execute("DELETE FROM flows_consensus_leases WHERE run_id=?", (run,))
    execute("UPDATE flows_runs SET claim_host_id='peer',claim_pid=1,claim_nonce='fence',claimed_at_ms=1 WHERE run_id=?",
            (run,))
    rejected(travel("rewind-workflow", request), "busy")
    execute("UPDATE flows_runs SET claim_host_id=NULL,claim_pid=NULL,claim_nonce=NULL,claimed_at_ms=NULL WHERE run_id=?",
            (run,))
    execute("UPDATE flows_runs SET cancel_requested_at_ms=1 WHERE run_id=?", (run,))
    rejected(travel("rewind-workflow", request), "busy")
    execute("UPDATE flows_runs SET cancel_requested_at_ms=NULL WHERE run_id=?", (run,))
    execute("UPDATE flows_runs SET waiting_reason='approval',waiting_token='outside' WHERE run_id=?", (run,))
    rejected(travel("rewind-workflow", request), "busy")
    execute("UPDATE flows_runs SET waiting_reason=NULL,waiting_token=NULL WHERE run_id=?", (run,))
    answer(travel("write-audit", {"id": "existing-audit", "runId": run, "frame": request["frame"],
                                  "status": "in_progress"}))
    rejected(travel("rewind-workflow", request), "busy")
    answer(travel("update-audit", {"id": "existing-audit", "patch": {"status": "failed"}}))
    rejected(travel("rewind-workflow", dict(request, auditId="existing-audit")), "invalid")
    rejected(travel("update-audit", {"id": "existing-audit",
                                    "patch": {"detail": {"protocol": "blood/native-rewind/v1"}}}), "invalid")

    # Fail the last SQL statement, after the suffix, attempts, and run state have been updated.
    prior = snapshot(run)
    execute("""CREATE TRIGGER fail_idle_rewind BEFORE INSERT ON flows_time_travel_audits
            WHEN NEW.id='audit:idle-source' BEGIN SELECT RAISE(IGNORE); END""")
    rejected(travel("rewind-workflow", request), "persistence_failed")
    assert snapshot(run) == prior
    execute("DROP TRIGGER fail_idle_rewind")
    execute("""CREATE TRIGGER fail_generation BEFORE INSERT ON flows_journal_generations
            WHEN NEW.run_id='idle-source' BEGIN SELECT RAISE(IGNORE); END""")
    rejected(travel("rewind-workflow", request), "persistence_failed")
    assert snapshot(run) == prior
    execute("DROP TRIGGER fail_generation")

    first_hit_count = len(list(observations.glob("*-count-lines")))
    later_hit_count = len(list(observations.glob("*-summarize")))
    original_suffix = query("""SELECT seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json
        FROM flows_journal_events WHERE run_id=? AND seq>? ORDER BY seq""", (run, cut))

    # Concurrent retries of the same request publish once and all receive the stored result.
    with ThreadPoolExecutor(max_workers=4) as lanes:
        results = list(lanes.map(lambda body: travel("rewind-workflow", body), [request] * 4))
    result = {"auditId": request["auditId"], "frame": request["frame"], "archived": len(original_suffix), "generation": 1}
    assert [answer(lane) for lane in results] == [result] * 4
    assert answer(travel("rewind-head", {"runId": run})) == {"generation": 1, "tail": cut}
    assert answer(travel("pending-audits")) == []
    archive = query("""SELECT seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json
        FROM flows_time_travel_archive WHERE run_id=? AND generation=0 ORDER BY seq""", (run,))
    assert archive == original_suffix
    status, waiting, finished, state = query("""SELECT status,waiting_reason,finished_at_ms,state_json
        FROM flows_runs WHERE run_id=?""", (run,))[0]
    assert (status, waiting, finished) == ("suspended", "released", None)
    envelope = json.loads(state)
    assert "result" not in envelope and envelope["definition"] == workflow["definition"]
    assert query("SELECT step_key_digest,state FROM flows_attempts WHERE run_id=?", (run,)) == [(kept, "succeeded")]
    rejected(travel("update-audit", {"id": request["auditId"], "patch": {"status": "failed"}}), "invalid")
    rejected(travel("rewind-workflow", dict(request, frame={"lineageId": run, "seq": cut - 1})), "invalid")

    drained = answer(invoke(["workflow-drain", path, observations], {"hostId": "rewind-test"}))
    assert drained["scanned"] == 1 and drained["runs"][0]["runId"] == run
    assert drained["runs"][0]["status"] == "completed"
    assert answer(invoke(["workflow-example", path, observations], workflow)) == expected
    assert len(list(observations.glob("*-count-lines"))) == first_hit_count
    assert len(list(observations.glob("*-summarize"))) == later_hit_count + 1
    assert answer(travel("rewind-workflow", request)) == result

    head = answer(travel("rewind-head", {"runId": run}))
    assert head == {"generation": 1, "tail": original["tail"]}
    rejected(travel("rewind-workflow", dict(request, auditId="stale-generation")), "busy")

    # Two new operation IDs racing against the same generation cannot both publish.
    proposals = [dict(request, auditId=f"new-{index}", expected=head) for index in range(2)]
    with ThreadPoolExecutor(max_workers=2) as lanes:
        contenders = list(lanes.map(lambda body: travel("rewind-workflow", body), proposals))
    assert sorted(lane.returncode for lane in contenders) == [0, 1]
    for lane in contenders:
        if lane.returncode == 0:
            assert answer(lane)["generation"] == 2
        else:
            rejected(lane, "busy")
    assert answer(travel("rewind-workflow", request)) == result

    # The durable receipt requires its own original-generation evidence on retry.
    execute("DELETE FROM flows_time_travel_archive WHERE run_id=? AND generation=0 AND seq=?", (run, original["tail"]))
    rejected(travel("rewind-workflow", request), "decode_failed")
    rejected(travel("write-audit", {"id": "forged", "runId": run, "frame": request["frame"], "status": "completed",
                                    "detail": {"protocol": "blood/native-rewind/v1"}}), "invalid")

    irreversible = "irreversible-complete"
    _, _, _, blocked = complete(irreversible, "publish-summary")
    prior = snapshot(irreversible)
    rejected(travel("rewind-workflow", blocked), "already_crossed")
    assert snapshot(irreversible) == prior

    workspace = "workspace-bound"
    _, _, _, blocked = complete(workspace)
    execute("INSERT INTO flows_time_travel_snapshots (run_id,lineage_id,seq,change_id) VALUES (?,?,1,'change')",
            (workspace, workspace))
    prior = snapshot(workspace)
    rejected(travel("rewind-workflow", blocked), "invalid")
    assert snapshot(workspace) == prior

    detached = "detached-source"
    _, _, _, blocked = complete(detached)
    execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
        VALUES (?,?,'detached-child','fork',0)""", (detached, blocked["expected"]["tail"]))
    prior = snapshot(detached)
    rejected(travel("rewind-workflow", blocked), "invalid")
    assert snapshot(detached) == prior

print("Rewound a completed Blood workflow atomically, resumed retained receipts, and verified stale and duplicate writers.")
