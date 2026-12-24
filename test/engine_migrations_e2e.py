"""Exercise native SQLite installation and upgrade through the public CLI."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def call(args, payload=None, *, error=None, cwd=None):
    request = json.dumps(payload).encode() if payload is not None else None
    result = subprocess.run([binary, *args], input=request, cwd=cwd, capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr.startswith(error.encode()), result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def migrate(path, **options):
    return call(["database", "migrate", "--state", path, "--json"], **options)


def query(path, sql, params=()):
    with sqlite3.connect(path) as db:
        return db.execute(sql, params).fetchall()


def earlier_store(path):
    assert len(migrate(path)) == 28
    with sqlite3.connect(path) as db:
        db.executescript("""
            DROP TABLE flows_consensus_leases;
            DROP INDEX flows_runs_pending_cancel_idx;
            DROP INDEX flows_runs_parked_page_idx;
            DELETE FROM flows_migrations WHERE migration_id IN (6,3009,3010,3011);
            UPDATE flows_migrations SET name='step-cache_sweep_indexes' WHERE migration_id=2002;
            INSERT INTO flows_runs (run_id,status,created_at_ms,owner_host_id,owner_pid,owner_nonce,heartbeat_at_ms,state_json)
                VALUES ('legacy','running',0,'old-host',31,'old-owner',24,'{}');
            INSERT INTO flows_clock_deadlines
                (flow_name,execution_id,clock_name,deferred_name,due_at_ms,completed_at_ms)
                VALUES ('Legacy','legacy','clock','wake',23,24);
            INSERT INTO flows_deferred_completions
                (flow_name,execution_id,deferred_name,completed_at_ms,exit_json,consumed_at_ms)
                VALUES ('Legacy','legacy','wake',24,'{"_tag":"Success","value":4}',25);
        """)


with tempfile.TemporaryDirectory(prefix="blood-migration-e2e-") as directory:
    root = Path(directory)
    state = root / "fresh.sqlite"
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(migrate, [state] * 8))
    assert sorted(map(len, outcomes)) == [0] * 7 + [28]
    assert stat.S_IMODE(state.stat().st_mode) == 0o600
    # SQLite enforces all generated schema constraints on normal workflow and plan commands.
    observations = root / "observations"
    observations.mkdir()
    request = {"runId": "fresh", "hostId": "migration", "payload": "a\nb",
               "definition": {"name": "Fresh", "steps": [
                   {"node": {"id": "source", "kind": "step", "dependsOn": [], "priority": 0},
                    "action": "system/input"},
                   {"node": {"id": "count", "kind": "step", "dependsOn": ["source"], "priority": 0},
                    "action": "count-lines", "inputFrom": {"from": "source", "path": []}},
               ]}}
    result = call(["workflow-example", state, observations], request)
    assert result == {"status": "completed", "outputs": [
        {"id": "source", "value": request["payload"]}, {"id": "count", "value": 2},
    ]}
    plan = call(["plan", "compile"], {"planId": "fresh", "flow": "Fresh", "nodes": []})
    assert call(["plan", "record", "--state", state, "--json"], {"plan": plan, "createdAtMs": 1}) == {"_tag": "Recorded"}
    assert call(["plan", "get", "fresh", "--state", state, "--json"]) == plan
    assert migrate(state) == []
    assert query(state, "PRAGMA integrity_check") == [("ok",)]
    assert query(state, "PRAGMA foreign_key_check") == []

    # A failed ledger write after the data backfills must roll back all pending
    # changes, including index, lease, journal, and ledger updates.
    earlier = root / "earlier.sqlite"
    earlier_store(earlier)
    with sqlite3.connect(earlier) as db:
        db.executescript("""
            CREATE TRIGGER reject_last BEFORE INSERT ON flows_migrations
            WHEN NEW.migration_id=3011 BEGIN SELECT RAISE(ABORT,'simulated error'); END;
        """)
    migrate(earlier, error="migration_sqlite")
    assert query(earlier, "SELECT migration_id FROM flows_migrations WHERE migration_id IN (6,3009,3010,3011)") == []
    assert query(earlier, "SELECT count(*) FROM flows_journal_events") == [(0,)]
    assert query(earlier, "SELECT name FROM sqlite_schema WHERE name IN ('flows_consensus_leases','flows_runs_pending_cancel_idx')") == []
    query(earlier, "DROP TRIGGER reject_last")
    assert [entry["id"] for entry in migrate(earlier)] == [6, 3009, 3010, 3011]
    assert query(earlier, "SELECT owner_host_id,owner_pid,granted_at_ms FROM flows_consensus_leases WHERE run_id='legacy'") == [
        ("old-host", 31, 24),
    ]
    assert query(earlier, "SELECT name FROM flows_migrations WHERE migration_id=2002") == [("step-cache_sweep_indexes",)]
    facts = query(earlier, "SELECT seq, source_id, event_type, payload_json FROM flows_journal_events ORDER BY seq")
    assert [seq for seq, *_ in facts] == [0, 1, 2, 3]
    for _, source, kind, payload in facts:
        name = "clock" if ".clock-" in kind else "wake"
        identity = json.dumps([kind, "Legacy", "legacy", name], separators=(",", ":")).encode()
        assert source == "flows.engine.backfill:" + sha256(identity).hexdigest()
        assert json.loads(payload)["executionId"] == "legacy"
    completed = [json.loads(payload) for _, _, kind, payload in facts if kind.endswith("deferred-completed")]
    assert completed[0]["metadataDigest"] is None
    assert migrate(earlier) == []
    query(earlier, "DELETE FROM flows_migrations WHERE migration_id=3002")
    migrate(earlier, error="migration_skipped 3002\n")

    # Detect absent ownership before issuing DDL, even if the block is above
    # every other applied package. Preserve ledgers with equivalent old names.
    alias = root / "alias.sqlite"
    migrate(alias)
    query(alias, "UPDATE flows_migrations SET name='foreign_plan' WHERE migration_id=4001")
    migrate(alias, error="migration_identity_mismatch 4001\n")
    unowned = root / "unowned.sqlite"
    with sqlite3.connect(unowned) as db:
        db.executescript("""
            CREATE TABLE flows_migrations (migration_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            INSERT INTO flows_migrations VALUES (900, 'unrelated_package');
        """)
    migrate(unowned, error="migration_block_unproven 1\n")
    before = root / "unsupported.sqlite"
    query(before, "CREATE TABLE _smithers_legacy (payload TEXT)")
    migrate(before, error="unsupported_database_file\n")
    assert query(before, "SELECT name FROM sqlite_schema") == [("_smithers_legacy",)]
    symlink = root / "linked.sqlite"
    symlink.symlink_to(state)
    migrate(symlink, error="migration_sqlite file_type")
    assert len(migrate("relative.sqlite", cwd=root)) == 28

print("Native migration tests passed concurrent installation, workflow and plan use, lease and journal backfill, and atomic rollback.")
