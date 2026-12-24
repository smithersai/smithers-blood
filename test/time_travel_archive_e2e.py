"""Exercise the archive transaction with owner fences and real SQLite projections."""

import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 80161
parent_owner = {"hostId": "host-a", "pid": 1, "nonce": "parent"}
child_owner = {"hostId": "host-b", "pid": 2, "nonce": "child"}
initial = {"flowName": "RewindFixture", "version": 1, "payload": {"past": True}}
started = "flows.engine.attempt-started"
finished = "flows.engine.attempt-finished"
decision = "flows.engine.run-decision"
effect = "flows.time-travel.effect-boundary"
parent = "root"


def invoke(args, body=None, *, error=None):
    result = subprocess.run([binary, *args], input=None if body is None else json.dumps(body).encode(),
                            timeout=30, capture_output=True)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def insert(sql, run, owner=None, *, completed=False, state=initial):
    if owner is not None:
        sql.execute("""INSERT INTO flows_runs
            (run_id,status,created_at_ms,state_json,owner_host_id,owner_pid,owner_nonce,heartbeat_at_ms)
            VALUES (?,'running',0,?,?,?,?,0)""", (run, json.dumps(state), *owner.values()))
    else:
        sql.execute("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,?,0,?)",
                    (run, "completed" if completed else "pending", json.dumps(state)))


def add(sql, run, seq, kind, body, lineage="own"):
    sql.execute("""INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'test-source',?,?,?, ?,?)""",
                (run, seq, f"{run}:event:{seq}", seq, seq + 2, kind, json.dumps(body), json.dumps({"lineageId": lineage})))


def attempt(sql, run, key):
    sql.execute("""INSERT INTO flows_attempts
      (run_id,step_key_digest,attempt,state,started_at_ms,finished_at_ms,heartbeat_at_ms,checkpoint_json,error_json,
        outcome_json,meta_json)
      VALUES (?,?,0,'succeeded',1,2,3,'4','null','{"value":7}','{"retained":true,"effectCrossing":"succeeded"}')""",
                (run, key))


def ref(key):
    return {"stepKeyDigest": key, "attempt": 0}


def projection(run, name, *, clock=False):
    return {"executionId": run, "flowName": initial["flowName"], "clockName" if clock else "deferredName": name}


with tempfile.TemporaryDirectory(prefix="blood-rewind-archive-") as scratch:
    path = Path(scratch) / "engine.sqlite"
    invoke(["database", "migrate", "--state", path, "--json", "--time-travel"])

    def travel(verb, body, **options):
        return invoke(["time-travel", verb, "--state", path, "--json"], body, **options)

    command = {"runId": parent, "owner": parent_owner, "frame": {"lineageId": "own", "seq": 10}}
    child_fences = {"childOwners": [{"runId": "child", "owner": child_owner}]}
    receipt = {"id": "duplicate", "auditId": "rewind", "effectId": "effect", "receipt": {"opaque": True}}
    with sqlite3.connect(path) as sql:
        insert(sql, parent, parent_owner, state={**initial, "payload": "future"})
        insert(sql, "child", child_owner)
        insert(sql, "terminal", completed=True)
        insert(sql, "detached")
        insert(sql, "before")
        insert(sql, "compacted", parent_owner)
        insert(sql, "native-envelope", parent_owner, state={**initial, "bloodWorkflow": "existing"})
        sql.executemany("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
            VALUES (?,?,?,'child',?)""", [(parent, 11, "child", 1), ("child", 0, "terminal", 1),
                                          (parent, 12, "detached", 0), (parent, 3, "before", 1)])
        add(sql, parent, 0, decision, {"state": initial})
        add(sql, parent, 1, started, ref("finished"))
        add(sql, parent, 2, finished, ref("finished"))
        add(sql, parent, 3, started, ref("crossed"))
        add(sql, parent, 4, "unrelated", {})
        add(sql, parent, 5, effect, {"effect": {"status": "succeeded", "runId": parent, "id": "root:crossed:0"}})
        add(sql, parent, 6, started, ref("uncrossed"))
        add(sql, parent, 7, "flows.engine.clock-scheduled", projection(parent, "kept", clock=True))
        add(sql, parent, 8, "flows.engine.deferred-completed", projection(parent, "kept"))
        add(sql, parent, 9, "unrelated", {}, "foreign")
        add(sql, parent, 10, decision, {"state": initial})
        add(sql, parent, 11, finished, ref("crossed"))
        add(sql, parent, 12, finished, ref("uncrossed"))
        add(sql, parent, 13, started, ref("future"))
        add(sql, parent, 14, finished, ref("future"))
        add(sql, parent, 15, "flows.engine.clock-completed", projection(parent, "kept", clock=True))
        add(sql, parent, 16, "flows.engine.deferred-consumed", projection(parent, "kept"))
        add(sql, parent, 17, "flows.engine.clock-scheduled", projection(parent, "later", clock=True))
        add(sql, parent, 18, "flows.engine.deferred-completed", projection(parent, "later"))
        add(sql, parent, 19, decision, {"state": {**initial, "payload": "future"}})
        for name in ["finished", "crossed", "uncrossed", "future"]:
            attempt(sql, parent, name)
        for run in ["child", "terminal", "detached", "before"]:
            add(sql, run, 0, "unrelated", {})
            add(sql, run, 1, finished, ref("step"))
            attempt(sql, run, "step")
        for run, seq in [(parent, 5), (parent, 12), ("child", 1), ("terminal", 1), ("detached", 1)]:
            sql.execute("INSERT INTO flows_time_travel_snapshots (run_id,lineage_id,seq,change_id) VALUES (?,'own',?,'anchor')",
                        (run, seq))
            sql.execute("INSERT INTO flows_journal_checkpoints (run_id,seq,state_json,created_at_ms) VALUES (?,?,'null',1)",
                        (run, seq))
        sql.execute("""INSERT INTO flows_journal_checkpoints (run_id,seq,state_json,created_at_ms,compacted_at_ms)
            VALUES ('compacted',0,'null',1,2)""")
        sql.execute("""INSERT INTO flows_journal_dedup (run_id,source_id,source_seq,event_id,seq,content_hash)
            VALUES ('child','old',0,'child:dedup',0,?)""", ("0"*64,))
        for name in ["kept", "later", "other"]:
            sql.execute("""INSERT INTO flows_clock_deadlines
              (flow_name,execution_id,clock_name,deferred_name,due_at_ms,completed_at_ms)
              VALUES (?,? ,?,?,1,3)""", (initial["flowName"], parent, name, name))
            sql.execute("""INSERT INTO flows_deferred_completions
              (flow_name,execution_id,deferred_name,exit_json,completed_at_ms,consumed_at_ms)
              VALUES (?,?,?,'null',1,2)""", (initial["flowName"], parent, name))

    assert travel("record-receipt", receipt) is True
    travel("archive-and-truncate", {**command, "owner": child_owner, **child_fences}, error="fence_lost")
    travel("archive-and-truncate", command, error="fence_lost")
    travel("archive-and-truncate", {**command, "frame": {"lineageId": "foreign", "seq": 10}, **child_fences},
           error="not_found")
    travel("archive-and-truncate", {**command, "runId": "compacted", "frame": {"lineageId": "own", "seq": 0}},
           error="not_found")
    travel("archive-and-truncate", {**command, "runId": "native-envelope", "frame": {"lineageId": "own", "seq": 0}},
           error="not_found")
    travel("archive-and-truncate", {**command, **child_fences, "receipts": [receipt]}, error="persistence_failed")
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_archive").fetchone() == (0,)
        assert sql.execute("SELECT COUNT(*) FROM flows_journal_events WHERE run_id=?", (parent,)).fetchone() == (20,)
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_edges").fetchone() == (4,)
        assert sql.execute("SELECT COUNT(*) FROM flows_journal_generations").fetchone() == (0,)
        assert json.loads(sql.execute("SELECT state_json FROM flows_runs WHERE run_id=?", (parent,)).fetchone()[0])["payload"] == "future"

    with sqlite3.connect(path) as sql:
        sql.execute("""CREATE TRIGGER archive_skip BEFORE INSERT ON flows_time_travel_archive
            WHEN NEW.run_id='root' AND NEW.seq=12 BEGIN SELECT RAISE(IGNORE); END""")
    travel("archive-and-truncate", {**command, **child_fences}, error="persistence_failed")
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_archive").fetchone() == (0,)
        assert sql.execute("SELECT COUNT(*) FROM flows_journal_events WHERE run_id='root'").fetchone() == (20,)
        sql.execute("DROP TRIGGER archive_skip")
        sql.execute("""CREATE TRIGGER prune_skip BEFORE DELETE ON flows_journal_events
            WHEN OLD.run_id='root' AND OLD.seq=12 BEGIN SELECT RAISE(IGNORE); END""")
    travel("archive-and-truncate", {**command, **child_fences}, error="persistence_failed")
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT COUNT(*) FROM flows_time_travel_archive").fetchone() == (0,)
        assert sql.execute("SELECT COUNT(*) FROM flows_journal_events WHERE run_id='root'").fetchone() == (20,)
        sql.execute("DROP TRIGGER prune_skip")

    assert travel("archive-and-truncate", {**command, **child_fences, "receipts": [{**receipt, "id": "cut"}]}) == {
        "archived": 13, "orphaned": [{"parentRunId": parent, "parentSeq": 12, "childRunId": "detached",
                                      "kind": "child", "attached": False}]}
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT seq FROM flows_journal_events WHERE run_id=? ORDER BY seq", (parent,)).fetchall() == [(i,) for i in range(11)]
        assert sql.execute("SELECT run_id,generation,after_seq FROM flows_journal_generations ORDER BY run_id").fetchall() == [
            ("child", 1, -1), (parent, 1, 10), ("terminal", 1, -1)]
        assert sql.execute("SELECT generation,seq FROM flows_time_travel_archive WHERE run_id=? ORDER BY seq", (parent,)).fetchall() == [
            (0, i) for i in range(11, 20)]
        assert sql.execute("SELECT child_run_id FROM flows_time_travel_edges ORDER BY child_run_id").fetchall() == [("before",), ("detached",)]
        assert sql.execute("SELECT run_id FROM flows_journal_dedup").fetchall() == []
        assert sql.execute("SELECT run_id,seq FROM flows_journal_checkpoints ORDER BY run_id,seq").fetchall() == [
            ("compacted", 0), ("detached", 1), (parent, 5)]
        assert sql.execute("SELECT run_id,seq FROM flows_time_travel_snapshots ORDER BY run_id,seq").fetchall() == [
            ("detached", 1), (parent, 5)]
        assert sql.execute("SELECT deferred_name,consumed_at_ms FROM flows_deferred_completions ORDER BY deferred_name").fetchall() == [
            ("kept", None), ("other", 2)]
        assert sql.execute("SELECT clock_name,completed_at_ms FROM flows_clock_deadlines ORDER BY clock_name").fetchall() == [
            ("kept", None), ("other", 3)]
        assert sql.execute("SELECT id FROM flows_time_travel_receipts ORDER BY id").fetchall() == [("cut",), ("duplicate",)]
        rows = sql.execute("""SELECT step_key_digest,state,finished_at_ms,heartbeat_at_ms,checkpoint_json,error_json,outcome_json,meta_json
          FROM flows_attempts WHERE run_id=? ORDER BY step_key_digest""", (parent,)).fetchall()
        assert [row[:7] for row in rows] == [
            ("crossed", "running", None, None, None, None, '{"value":7}'),
            ("finished", "succeeded", 2, 3, "4", "null", '{"value":7}'),
            ("uncrossed", "running", None, None, None, None, None)]
        assert [json.loads(row[7]) for row in rows] == [
            {"retained": True, "effectCrossing": "succeeded"},
            {"retained": True, "effectCrossing": "succeeded"},
            {"retained": True}]
        assert sql.execute("SELECT run_id FROM flows_attempts WHERE run_id!='root' ORDER BY run_id").fetchall() == [
            ("before",), ("detached",)]
        assert json.loads(sql.execute("SELECT state_json FROM flows_runs WHERE run_id=?", (parent,)).fetchone()[0]) == initial
        add(sql, parent, 11, "fresh-timeline", {"second": True})

    assert travel("archive-and-truncate", command)["archived"] == 1
    for generation in [0, 1]:
        assert travel("archived-at", {"runId": parent, "seq": 11, "generation": generation}) is True
    assert travel("archived-at", {"runId": parent, "seq": 11, "generation": 2}) is False

    rng = random.Random(seed)
    with sqlite3.connect(path) as sql:
        histories = {}
        for case in range(20):
            run = f"random:{case}"
            insert(sql, run, parent_owner)
            timeline = sorted(rng.sample(range(1, 110), rng.randrange(3, 15)))
            for seq in timeline:
                add(sql, run, seq, "event", {"seq": seq})
            histories[run] = timeline
    for run, timeline in histories.items():
        cut = rng.choice([0, *timeline])
        actual = travel("archive-and-truncate", {**command, "runId": run, "frame": {"lineageId": "own", "seq": cut}})
        assert actual == {"archived": sum(seq > cut for seq in timeline), "orphaned": []}
        with sqlite3.connect(path) as sql:
            assert sql.execute("SELECT seq FROM flows_journal_events WHERE run_id=? ORDER BY seq", (run,)).fetchall() == [
                (seq,) for seq in timeline if seq <= cut]
            assert sql.execute("SELECT seq FROM flows_time_travel_archive WHERE run_id=? ORDER BY seq", (run,)).fetchall() == [
                (seq,) for seq in timeline if seq > cut]

print(f"Verified generation archives, owner fences, causal wait and attempt projection, atomic rollback, and 20 seeded cuts with seed {seed}.")
