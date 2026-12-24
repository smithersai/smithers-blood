"""Exercise the root-only SQL fork through the normal CLI and SQLite adapters."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
seed = 80021
finished = "flows.engine.attempt-finished"
decision = "flows.engine.run-decision"
crossing = "flows.time-travel.effect-boundary"
ready = {"version": 1, "flowName": "ForkFixture", "payload": "initial"}


def call(args, payload=None, *, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(payload).encode() if payload is not None else None,
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def run(sql, name, value=ready, parent=None, status="pending"):
    sql.execute("INSERT INTO flows_runs (run_id,status,parent_run_id,created_at_ms,state_json) VALUES (?,?,?,0,?)",
                (name, status, parent, json.dumps(value)))


def record(sql, name, seq, kind, body, lineage="lineage"):
    sql.execute("""INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'source',?,0,?,?,?)""",
                (name, seq, f"{name}:{seq}", seq, kind, json.dumps(body),
                 json.dumps({} if lineage is None else {"lineageId": lineage})))


def attempt(sql, name, key, count=0):
    sql.execute("""INSERT INTO flows_attempts
      (run_id,step_key_digest,attempt,state,started_at_ms,finished_at_ms,outcome_json,meta_json)
      VALUES (?,?,?,'succeeded',0,1,'{"origin":true}','{}')""", (name, key, count))


def edge(parent, seq, child):
    return {"parentRunId": parent, "parentSeq": seq, "childRunId": child, "kind": "fork", "attached": False}


with tempfile.TemporaryDirectory(prefix="blood-create-fork-") as directory:
    path = Path(directory) / "state.sqlite"
    call(["database", "migrate", "--state", path, "--json", "--time-travel"])

    def travel(verb, entry, **options):
        return call(["time-travel", verb, "--state", path, "--json"], entry, **options)

    def frame(run, seq, lineage="lineage"):
        return {"runId": run, "frame": {"lineageId": lineage, "seq": seq}}

    def create(run, seq, *, lineage="lineage", child=None, error=None, **extra):
        request = {**frame(run, seq, lineage), **extra}
        if child is not None:
            request["childRunId"] = child
        return travel("create-root-fork", request, error=error)

    with sqlite3.connect(path) as sql:
        run(sql, "root", {**ready, "payload": "too late"}, status="completed")
        run(sql, "idle")
        run(sql, "live")
        sql.execute("""UPDATE flows_runs SET status='running',owner_host_id='fixture',
          owner_pid=7,owner_nonce='live',heartbeat_at_ms=0 WHERE run_id='live'""")
        run(sql, "guarded", parent="idle")
        run(sql, "active-child")
        run(sql, "compacted")
        run(sql, "empty")
        run(sql, "cycle-x")
        run(sql, "cycle-y", parent="cycle-x")
        sql.execute("UPDATE flows_runs SET parent_run_id='cycle-y' WHERE run_id='cycle-x'")
        sql.execute("INSERT INTO flows_run_parents (child_id,parent_id,seq) VALUES ('active-child','live',0)")
        sql.execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
          VALUES ('live',0,'idle','fork',0)""")
        sql.execute("""INSERT INTO flows_journal_checkpoints
          (run_id,seq,state_json,created_at_ms,compacted_at_ms) VALUES ('compacted',0,'null',0,0)""")
        record(sql, "root", 1, decision, {"state": {**ready, "payload": {"early": True},
               "result": 4, "cancellation": {"interruptedAtMs": 1}}})
        record(sql, "root", 2, "foreign", {}, "other")
        attempt(sql, "root", "old")
        record(sql, "root", 3, finished, {"stepKeyDigest": "old", "attempt": 0}, None)
        attempt(sql, "root", "future")
        record(sql, "root", 4, crossing, {"effect": {"id": "root:future:0", "runId": "root", "tier": "irreversible"}})
        record(sql, "root", 5, finished, {"stepKeyDigest": "future", "attempt": 0})
        record(sql, "root", 6, decision, {"state": {**ready, "payload": "future"}})
        for seq in [1, 3, 4, 6]:
            sql.execute("INSERT INTO flows_time_travel_snapshots (run_id,lineage_id,seq,change_id) VALUES ('root','lineage',?,?)",
                        (seq, f"anchor:{seq}"))

    assert create("absent", 0, error="not_found") is None
    assert create("guarded", 0, error="live_parent") is None
    assert create("active-child", 0, error="live_parent") is None
    assert create("compacted", 0, error="not_found") is None
    assert create("cycle-x", 0, child="cycle-fork") == {"runId": "cycle-fork", "edge": edge("cycle-x", 0, "cycle-fork")}
    assert create("root", 2, error="not_found") is None
    assert create("root", 9, error="not_found") is None
    assert create("root", 4, error="already_crossed") is None
    assert create("root", 3, child="root", error="invalid") is None
    assert create("root", 3, child="unsupported", rebinding={"children": []}, error="invalid_input") is None
    assert create("root", 3, child="no-edit", override={"stepKeyDigest": "future", "result": False},
                  error="not_found") is None

    reservation = travel("reserve-fork", frame("root", 3))
    assert reservation == "root:fork:3:1"
    assert create("empty", 0, child=reservation, error="invalid") is None
    assert create("root", 5, child=reservation, error="invalid") is None
    with sqlite3.connect(path) as sql:
        sql.execute("""CREATE TRIGGER fail_fork_marker BEFORE INSERT ON flows_journal_events
          WHEN NEW.event_type='flows.time-travel.fork-created' AND NEW.run_id='root:fork:3:1'
          BEGIN SELECT RAISE(ABORT,'test: failed marker'); END""")
    assert create("root", 3, child=reservation, error="persistence_failed") is None
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT run_id FROM flows_runs WHERE run_id IN (?, 'no-edit')", (reservation,)).fetchall() == []
        assert sql.execute("SELECT child_run_id FROM flows_time_travel_fork_intents").fetchall() == [(reservation,)]
        assert sql.execute("SELECT child_run_id FROM flows_time_travel_edges WHERE child_run_id=?", (reservation,)).fetchall() == []
        assert sql.execute("SELECT run_id FROM flows_journal_events WHERE run_id=?", (reservation,)).fetchall() == []
        assert sql.execute("SELECT run_id FROM flows_attempts WHERE run_id=?", (reservation,)).fetchall() == []
        sql.execute("DROP TRIGGER fail_fork_marker")

    assert create("root", 3, child=reservation, override={"stepKeyDigest": "old", "result": None},
                  rebinding={"payload": None}) == {"runId": reservation, "edge": edge("root", 3, reservation)}
    with sqlite3.connect(path) as sql:
        row = sql.execute("SELECT status,parent_run_id,lineage_id,round_ordinal,state_json FROM flows_runs WHERE run_id=?",
                          (reservation,)).fetchone()
        assert row[:4] == ("pending", "root", reservation, 0)
        assert json.loads(row[4]) == {**ready, "payload": None, "forkKeyRunIds": ["root"]}
        rows = sql.execute("SELECT seq,event_id,source_seq FROM flows_journal_events WHERE run_id=? ORDER BY seq",
                           (reservation,)).fetchall()
        assert rows == [(i, f"fork:{reservation}:root:{i}", i) for i in [1, 2, 3]] + [
            (4, f"fork:{reservation}:created", 4)]
        assert sql.execute("SELECT step_key_digest,outcome_json FROM flows_attempts WHERE run_id=?", (reservation,)).fetchall() == [
            ("old", "null")]
        assert sql.execute("SELECT outcome_json FROM flows_attempts WHERE run_id='root' AND step_key_digest='old'").fetchone() == (
            '{"origin":true}',)
        assert sql.execute("SELECT seq FROM flows_time_travel_snapshots WHERE run_id=? ORDER BY seq", (reservation,)).fetchall() == [(1,), (3,)]
        assert sql.execute("SELECT child_run_id FROM flows_time_travel_fork_intents").fetchall() == []
    assert travel("state-at", frame(reservation, 2, "new-lineage"))["state"]["payload"] is None
    second = create(reservation, 4)
    with sqlite3.connect(path) as sql:
        markers = sql.execute("""SELECT seq,source_seq FROM flows_journal_events
          WHERE run_id=? AND event_type='flows.time-travel.fork-created' ORDER BY seq""", (second["runId"],)).fetchall()
        assert markers == [(4, 4), (5, 5)]
        state = sql.execute("SELECT state_json FROM flows_runs WHERE run_id=?", (second["runId"],)).fetchone()[0]
        assert json.loads(state)["forkKeyRunIds"] == [reservation, "root"]

    late = travel("reserve-fork", frame("absent", 6))
    with sqlite3.connect(path) as sql:
        sql.execute("""UPDATE flows_time_travel_fork_intents SET reclaimed_at_ms=9007199254740989,
          forgotten_at_ms=3 WHERE child_run_id=?""", (late,))
    assert create("absent", 6, child=late, error="fence_lost") is None
    with sqlite3.connect(path) as sql:
        assert sql.execute("SELECT reclaimed_at_ms,forgotten_at_ms FROM flows_time_travel_fork_intents WHERE child_run_id=?",
                           (late,)).fetchone() == (9007199254740990, None)
    assert travel("forget-fork", {"childRunId": late, "reclaimedAtMs": 9007199254740989}) is False

    with ThreadPoolExecutor(max_workers=6) as workers:
        parallel = list(workers.map(lambda _: create("empty", 0)["runId"], range(6)))
    assert set(parallel) == {f"empty:fork:0:{i}" for i in range(1, 7)}

    rng = random.Random(seed)
    receipts = {}
    with sqlite3.connect(path) as sql:
        run(sql, "seeded")
        for i in range(24):
            key = f"attempt:{i}"
            attempt(sql, "seeded", key, i)
            if rng.choice([False, True]):
                seq = i + 1
                owner = rng.choice(["lineage", "foreign", None])
                receipts[seq] = (key, i, owner)
                record(sql, "seeded", seq, finished, {"stepKeyDigest": key, "attempt": i}, owner)
            else:
                record(sql, "seeded", i + 1, "example", {}, "lineage")
    for cut in rng.sample(range(25), 12):
        owner = receipts[cut][2] if cut in receipts else None
        child = create("seeded", cut, lineage=owner or "lineage")
        with sqlite3.connect(path) as sql:
            actual = sql.execute("SELECT step_key_digest,attempt FROM flows_attempts WHERE run_id=?", (child["runId"],)).fetchall()
            assert set(actual) == {(key, i) for seq, (key, i, _) in receipts.items() if seq <= cut}

print(f"Verified read and write fences, copied state and attempts, rollback, six writers, and seeded prefixes with seed {seed}.")
