"""Compare durable lineage traversal with independent fixtures and a seeded oracle."""

from collections import deque
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def call(args, payload=None):
    result = subprocess.run([binary, *args], input=json.dumps(payload).encode() if payload is not None else None,
                            capture_output=True, timeout=30)
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def edge(parent, seq, child, kind="child", attached=True):
    return {"parentRunId": parent, "parentSeq": seq, "childRunId": child, "kind": kind, "attached": attached}


def stored(sql, record):
    sql.execute("""INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
        VALUES (?,?,?,?,?)""", tuple(record.values()))


def event(sql, parent, seq, id_, kind, payload):
    sql.execute("""INSERT INTO flows_journal_events
       (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
       VALUES (?,?,?,'lineage-source',?,0,?,?,'{}')""", (parent, seq, id_, seq, kind, json.dumps(payload)))


def spawn(sql, parent, seq, child, *, source=None, attached=True, status="succeeded"):
    event(sql, parent, seq, f"{parent}:{seq}", "flows.time-travel.effect-boundary", {
        "effect": {"kind": "flows/engine-store/child-spawn", "runId": source or parent, "status": status,
                   "output": {"childRunId": child, "attached": attached}},
    })


def continuation(sql, parent, seq, child, *, inherited=False):
    event(sql, parent, seq, ("fork:" if inherited else "original:") + f"{parent}:{seq}",
          "flows.engine.run-decision", {"decision": "handed-off", "nextExecutionId": child})


def descendants(state, root, seq):
    return call(["time-travel", "descendants", "--state", state, "--json"],
                {"runId": root, "frame": {"lineageId": "root-lineage", "seq": seq}})


def expected(records, root, cutoff):
    indexed = {}
    for record in records:
        indexed.setdefault(record["parentRunId"], []).append(record)
    pending = deque([root])
    result = {"attached": [], "detached": []}
    seen = {"attached": {root}, "detached": {root}}
    while pending:
        parent = pending.popleft()
        for record in sorted(indexed.get(parent, []), key=lambda item: item["parentSeq"]):
            child = record["childRunId"]
            group = "attached" if record["attached"] else "detached"
            if child in seen[group] or (parent == root and record["parentSeq"] <= cutoff):
                continue
            seen[group].add(child)
            result[group].append(record)
            if group == "attached":
                pending.append(child)
    return result


with tempfile.TemporaryDirectory(prefix="blood-lineage-e2e-") as directory:
    state = Path(directory) / "state.sqlite"
    call(["database", "migrate", "--state", state, "--json", "--time-travel"])
    linked = edge("root", 5, "fork-child", "fork")
    separated = edge("root", 6, "fork-detached", "fork", False)
    with sqlite3.connect(state) as sql:
        stored(sql, edge("root", 4, "before", "fork"))
        stored(sql, separated)
        stored(sql, linked)
        stored(sql, edge("fork-detached", 0, "hidden"))
        spawn(sql, "root", 7, "fork-child")
        spawn(sql, "root", 8, "live")
        spawn(sql, "root", 9, "spoof", source="another-run")
        continuation(sql, "root", 10, "handoff")
        continuation(sql, "root", 11, "copied-handoff", inherited=True)
        spawn(sql, "root", 12, "unfinished", status="intended")
        spawn(sql, "live", 0, "grandchild")
        spawn(sql, "live", 1, "root")
        spawn(sql, "grandchild", 0, "live")
        spawn(sql, "grandchild", 1, "detached-grandchild", attached=False)
    assert descendants(state, "root", 4) == {
        "attached": [linked, edge("root", 8, "live"), edge("live", 0, "grandchild")],
        "detached": [separated, edge("root", 10, "handoff", "continuation", False),
                     edge("grandchild", 1, "detached-grandchild", attached=False)],
    }
    assert descendants(state, "root", 12) == {"attached": [], "detached": []}
    assert descendants(state, "missing", 0) == {"attached": [], "detached": []}

    generator = random.Random(79841)
    with sqlite3.connect(state) as sql:
        seeded = []
        for i in range(100):
            parent = generator.randrange(100)
            if parent == i:
                continue
            record = edge(f"random-{parent}", generator.randrange(20), f"random-{i}", "fork",
                          bool(generator.randrange(2)))
            stored(sql, record)
            seeded.append(record)
    for _ in range(48):
        root, seq = f"random-{generator.randrange(100)}", generator.randrange(20)
        assert descendants(state, root, seq) == expected(seeded, root, seq)

print("Time-travel lineage matched the origin boundary, provenance checks, cycles, and 48 seeded graph queries.")
