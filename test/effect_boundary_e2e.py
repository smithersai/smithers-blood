"""Check the time-travel projection over real SQLite journal entries."""

import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
kind = "flows.time-travel.effect-boundary"
seed = 72731


def effect(run, key, status, **fields):
    return {"id": key, "kind": "command", "tier": "irreversible", "runId": run,
            "lineageId": "lineage", "status": status, **fields}


def insert(db, run, seq, value, event=kind, version=1):
    event_id = f"flows:event:{len(run)}:{run}7:fixture{seq}"
    db.execute("INSERT INTO flows_journal_events VALUES (?, ?, ?, 'fixture', ?, 0, ?, ?, '{}')",
               (run, seq, event_id, seq, event, json.dumps({"version": version, "effect": value})))


def inspect(path, run, *parameters, error=None):
    result = subprocess.run([binary, "journal", "effects", run, "--state", path, "--json", *parameters],
                            capture_output=True, timeout=12)
    if error:
        assert result.returncode == 1 and result.stdout == b"", result
        reported = json.loads(result.stderr)
        assert reported == (error if isinstance(error, dict) else {"error": error}), reported
        return None
    assert result.returncode == 0 and result.stderr == b"", result
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="smithers-effect-boundary-") as scratch:
    path = Path(scratch).resolve() / "journal.sqlite"
    with sqlite3.connect(path) as writer:
        writer.executescript("""
            CREATE TABLE flows_journal_events (
              run_id TEXT NOT NULL, seq INTEGER NOT NULL, event_id TEXT NOT NULL UNIQUE,
              source_id TEXT NOT NULL, source_seq INTEGER NOT NULL, emitted_at_ms INTEGER NOT NULL,
              event_type TEXT NOT NULL, payload_json TEXT NOT NULL, meta_json TEXT NOT NULL,
              PRIMARY KEY (run_id, seq), UNIQUE (run_id, source_id, source_seq)
            );
            CREATE INDEX flows_journal_events_run_event_type_idx ON flows_journal_events (run_id, event_type, seq);
            CREATE TABLE flows_journal_checkpoints (
              run_id TEXT NOT NULL, seq INTEGER NOT NULL, state_json TEXT NOT NULL,
              created_at_ms INTEGER NOT NULL, compacted_at_ms INTEGER,
              PRIMARY KEY (run_id, seq)
            );
        """)
        rng = random.Random(seed)
        facts = []
        chosen = []
        for index in range(64):
            start = index
            final = 128 + index
            address = f"step-{index}"
            evidence = {"idempotencyKey": address, "attempt": index, "providerStream": index % 2 == 0}
            intended = effect("generated", address, "intended", input={"index": index}, **evidence)
            facts.append((start, intended))
            status = rng.choice(("intended", "succeeded", "unknown"))
            if status == "intended":
                chosen.append({**intended, "seq": start, "durableBoundary": True})
                continue
            terminal = effect("generated", address, status, output=None, residue="", **evidence)
            facts.append((final, terminal))
            chosen.append({**terminal, "seq": final, "durableBoundary": True})
        rng.shuffle(facts)
        for seq, value in facts:
            insert(writer, "generated", seq, value)
        insert(writer, "generated", 500, {"not": "a boundary"}, event="ordinary.event")
        writer.commit()
        assert inspect(path, "generated") == sorted(chosen, key=lambda item: item["seq"])
        assert inspect(path, "generated", "--after", "100") == sorted(
            (item for item in chosen if item["seq"] > 100), key=lambda item: item["seq"],
        )

        for run, statuses in (("two-terminals", ("intended", "succeeded", "unknown")),
                              ("backward", ("succeeded", "intended")),
                              ("reopen", ("intended", "intended"))):
            for index, status in enumerate(statuses):
                insert(writer, run, index, effect(run, "same", status))
        insert(writer, "identity", 0, effect("identity", "same", "intended", attempt=0))
        insert(writer, "identity", 1, effect("identity", "same", "succeeded", attempt=1))
        insert(writer, "bad-version", 0, effect("bad-version", "bad", "intended"), version=2)
        insert(writer, "bad-optional", 0, effect("bad-optional", "bad", "intended", attempt=None))
        insert(writer, "forked-run", 0, effect("ancestor-run", "inherited", "succeeded", seq="ignored", output={"childRunId": "child"}))
        insert(writer, "compacted", 7, effect("compacted", "remaining", "succeeded"))
        writer.execute("INSERT INTO flows_journal_checkpoints VALUES ('compacted', 6, '{}', 1, 2)")
        for seq in range(10001):
            insert(writer, "too-many", seq, effect("too-many", f"bound-{seq}", "intended"))
        writer.commit()
        for run in ("two-terminals", "backward", "reopen", "identity", "bad-version", "bad-optional"):
            inspect(path, run, error="invalid_effect_boundary")
        inherited, = inspect(path, "forked-run")
        assert inherited["runId"] == "ancestor-run" and inherited["seq"] == 0
        inspect(path, "compacted", error={"error": "compacted", "checkpointSeq": 6})
        assert inspect(path, "compacted", "--after", "6")[0]["id"] == "remaining"
        inspect(path, "too-many", error="effect_boundary_limit")

print(f"Effect boundaries passed pinned journal decoding, monotone suffix folding, and 64 generated histories (seed {seed}).")
