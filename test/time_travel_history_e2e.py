"""Verify replay attempt boundaries and archive generation selection."""

import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def call(args, payload=None, *, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(payload).encode() if payload is not None else None,
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def event(sql, run, seq, kind, meta, payload):
    sql.execute("""INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'source',?,0,?,?,?)""", (run, seq, f"{run}:{seq}", seq, kind, json.dumps(payload), json.dumps(meta)))


with tempfile.TemporaryDirectory(prefix="blood-frame-history-") as directory:
    state = Path(directory) / "state.sqlite"
    call(["database", "migrate", "--state", state, "--json", "--time-travel"])

    def attempts(run, lineage, seq, **options):
        return call(["time-travel", "attempts-at", "--state", state, "--json"],
                    {"runId": run, "frame": {"lineageId": lineage, "seq": seq}}, **options)

    def archived(run, seq, generation=None, **options):
        position = {"runId": run, "seq": seq}
        if generation is not None:
            position["generation"] = generation
        return call(["time-travel", "archived-at", "--state", state, "--json"], position, **options)

    generator = random.Random(79901)
    events = {}
    started = "flows.engine.attempt-started"
    with sqlite3.connect(state) as sql:
        sql.execute("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES ('fork','pending',0,'{}')")
        sql.execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
            VALUES ('before',2,'fork','fork',0)""")
        for run in ("ordinary", "fork"):
            events[run] = []
            for seq in range(70):
                lineage = generator.choice(["main", "other", None])
                kind = generator.choice([started, started, "flows.engine.attempt-succeeded"])
                reference = {"stepKeyDigest": f"step:{generator.randrange(11)}", "attempt": generator.randrange(4)}
                event(sql, run, seq, kind, {"lineageId": lineage} if seq % 2 or lineage else {}, reference)
                events[run].append((seq, kind, lineage, reference))
        event(sql, "ordinary", 100, started, {}, {"stepKeyDigest": 3, "attempt": 1})
        sql.executemany("""INSERT INTO flows_time_travel_archive
            (run_id,generation,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json,archived_at_ms)
            VALUES ('archive',?,12,?,'source',0,1,'example','null','{}',2)""", [(0, "legacy"), (2, "rewound")])

    def oracle(run, lineage, horizon, inherit=False):
        distinct = {}
        for seq, kind, owner, entry in events[run]:
            if seq <= horizon and kind == started and (inherit or owner is None or owner == lineage):
                distinct[entry["stepKeyDigest"], entry["attempt"]] = entry
        return list(distinct.values())

    for _ in range(64):
        run = generator.choice(["ordinary", "fork"])
        lineage = generator.choice(["main", "other", "absent"])
        horizon = generator.randrange(85)
        assert attempts(run, lineage, horizon) == oracle(run, lineage, horizon, run == "fork")
    assert attempts("ordinary", "main", 100, error="decode_failed") is None
    assert attempts("absent", "main", 10) == []
    with sqlite3.connect(state) as sql:
        sql.execute("DELETE FROM flows_runs WHERE run_id='fork'")
    assert attempts("fork", "unrelated", 60) == oracle("fork", "unrelated", 60)

    assert archived("archive", 12) is True
    assert archived("archive", 12, 0) is True
    assert archived("archive", 12, 1) is False
    assert archived("archive", 12, 2) is True
    assert archived("archive", 13, 2) is False
    assert archived("unknown", 12, 0) is False
    assert archived("archive", 12, 9007199254740992, error="invalid_frame") is None

print("Frame history matched 64 seeded attempt-prefix queries and exact archive coordinates with seed 79901.")
