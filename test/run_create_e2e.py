"""Exercise the installed writer against isolated pinned Smithers SQLite schemas."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import time

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
initial = (fixtures / "run_store_v1001.sql").read_text()
revisions = (fixtures / "run_store_v1003.sql").read_text()
secret = "fixture-private-run-state"
state = (' { "version": 1, "flowName": "demo", "payload": "' + secret + '" }\n').encode()


def create(db, run_id, *opts, data=state, error=None):
    proc = subprocess.run(
        [binary, "runs", "create", run_id, "--state", db, "--json", *opts],
        input=data, capture_output=True, timeout=8,
    )
    assert secret.encode() not in proc.stdout + proc.stderr, proc
    if error is not None:
        assert proc.returncode == 1 and not proc.stdout, proc
        assert proc.stderr.decode().startswith(error), proc.stderr
        return None
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def revision(conn):
    return conn.execute("SELECT revision FROM flows_run_source WHERE singleton = 1").fetchone()[0]


def present(conn, run_id):
    return conn.execute("SELECT status FROM flows_runs WHERE run_id = ?", (run_id,)).fetchone()


with tempfile.TemporaryDirectory(prefix="smithers-blood-create-") as directory:
    root = Path(directory).resolve()
    db = root / "engine.sqlite"
    with closing(sqlite3.connect(db)) as peer:
        peer.executescript(initial + revisions)
        peer.execute("PRAGMA journal_mode=WAL")
        # The pinned engine-store's execution listing migration creates
        # indexed generated columns and updates the effective parent on INSERT.
        peer.executescript("""
            INSERT INTO flows_migrations (migration_id, name) VALUES (3006, 'engine-store_execution_listing');
            CREATE TABLE flows_run_parents (
                child_id TEXT NOT NULL, parent_id TEXT NOT NULL,
                seq INTEGER NOT NULL, PRIMARY KEY (child_id, parent_id)
            );
            ALTER TABLE flows_runs ADD COLUMN execution_parent_id TEXT;
            ALTER TABLE flows_runs ADD COLUMN execution_flow TEXT
                GENERATED ALWAYS AS (json_extract(state_json, '$.flowName')) VIRTUAL;
            ALTER TABLE flows_runs ADD COLUMN execution_lineage TEXT
                GENERATED ALWAYS AS (COALESCE(lineage_id, run_id)) VIRTUAL;
            CREATE INDEX flows_runs_listing_flow ON flows_runs (execution_flow, created_at_ms, run_id);
            CREATE TRIGGER flows_runs_effective_parent_insert AFTER INSERT ON flows_runs BEGIN
              UPDATE flows_runs SET execution_parent_id = COALESCE(NEW.parent_run_id,
                (SELECT parent_id FROM flows_run_parents WHERE child_id = NEW.run_id ORDER BY seq, parent_id LIMIT 1))
              WHERE run_id = NEW.run_id;
            END;
        """)
        begin = int(time() * 1000)
        first = create(db, "root")
        assert begin <= first["createdAtMs"] <= int(time() * 1000), first
        assert first["revision"] == revision(peer) and first["revision"] > 1
        assert peer.execute("SELECT status, state_json, owner_nonce, execution_flow FROM flows_runs").fetchall() == [
            ("pending", state.decode(), None, "demo")
        ]
        assert peer.execute("SELECT revision, deleted FROM flows_run_changes WHERE run_id = 'root'").fetchone() == (
            first["revision"], 0
        )
        create(db, "root", error="RunStoreError: constraint (SQLite 1555)")
        assert revision(peer) == first["revision"]

        step = create(db, "round-1", "--parent", "root", "--lineage", "root", "--round", "1")
        assert step["revision"] > first["revision"] and step["revision"] == revision(peer)
        assert peer.execute("""SELECT lineage_id, round_ordinal, execution_parent_id, execution_lineage
            FROM flows_runs WHERE run_id = 'round-1'""").fetchone() == (
            "root", 1, "root", "root"
        )
        # SQLite can report either of the two violated indexes here.
        create(db, "round-1", "--parent", "root", "--lineage", "root", "--round", "1",
               error="RunStoreError: constraint (SQLite ")
        create(db, "too-early", "--parent", "round-1", "--lineage", "root", "--round", "1",
               error="RunStoreError: invalid_run")
        create(db, "no-parent", "--parent", "missing", "--lineage", "root", "--round", "9",
               error="RunStoreError: invalid_run")
        create(db, "bad-parent", "--parent", "missing", error="RunStoreError: constraint (SQLite 787)")

        # Both writers run the lineage check inside their own write transaction.
        with ThreadPoolExecutor(max_workers=2) as pool:
            peer.execute("BEGIN IMMEDIATE")
            workers = []
            try:
                for run_id in ("round-2a", "round-2b"):
                    workers.append(subprocess.Popen(
                        [binary, "runs", "create", run_id, "--state", db, "--json", "--parent", "round-1",
                         "--lineage", "root", "--round", "2"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    ))
                pending = [pool.submit(worker.communicate, state, timeout=8) for worker in workers]
                assert all(worker.poll() is None for worker in workers)
            finally:
                peer.rollback()
            results = [(worker, future.result()) for worker, future in zip(workers, pending)]
            results = [(worker.returncode, stderr) for worker, (_, stderr) in results]
        assert sorted(results) == [(0, b""), (1, b"RunStoreError: invalid_run\n")], results
        assert peer.execute("SELECT count(*) FROM flows_runs WHERE lineage_id = 'root' AND round_ordinal = 2").fetchone() == (1,)

        before = revision(peer)
        peer.execute("BEGIN IMMEDIATE")
        try:
            create(db, "busy", error="RunStoreError: persistence_failed")
        finally:
            peer.rollback()
        assert present(peer, "busy") is None and revision(peer) == before
        for bad in [b"not JSON", b"[]{}", b"1e999", b'"\xff"', b"[" * 129 + b"0" + b"]" * 129,
                    b"[" + b"0," * 100001 + b"0]", rb'"\ud800"', rb'"\udfff"',
                    rb'{"\ud800":"ok"}', rb'"\ud800\u0061"']:
            create(db, "invalid", data=bad, error="RunStoreError: invalid_run")
        create(db, "flows.companion/run-store/no", error="RunStoreError: invalid_run")
        assert present(peer, "invalid") is None and revision(peer) == before
        escaped = rb'{"\uD800\uDC00":"\uD83D\uDE80", "literal":"\\ud800", "nul":"\u0000"}'
        create(db, "well-formed-escapes", data=escaped)
        create(db, "deep", data=b"[" * 128 + b"0" + b"]" * 128)
        create(db, "node-limit", data=b"[" + b"0," * 99998 + b"0]")
        create(db, "node-limit-exceeded", data=b"[" + b"0," * 99999 + b"0]", error="RunStoreError: invalid_run")
        cap = 16 * 1024 * 1024
        padded = b"{}" + b" " * (cap - 2)
        create(db, "byte-limit", data=padded)
        create(db, "byte-limit-exceeded", data=padded + b" ", error="ResourceLimitError")
        assert peer.execute("SELECT length(state_json) FROM flows_runs WHERE run_id = 'byte-limit'").fetchone() == (cap,)
        assert peer.execute("SELECT state_json FROM flows_runs WHERE run_id = 'well-formed-escapes'").fetchone() == (
            escaped.decode(),
        )
        before = revision(peer)
        peer.execute("INSERT INTO flows_migrations (migration_id, name) VALUES (1006, 'run-store_deferred_revisions')")
        peer.commit()
        create(db, "future", error="RunStoreError: persistence_failed (schema)")
        assert present(peer, "future") is None and revision(peer) == before
        peer.execute("DELETE FROM flows_migrations WHERE migration_id = 1006")
        peer.commit()

        # Missing or wrong publication must roll back a successful INSERT.
        peer.executescript("""
            DROP TRIGGER flows_runs_effective_parent_insert;
            DROP TRIGGER flows_runs_revision_insert;
        """)
        create(db, "unpublished", error="RunStoreError: persistence_failed (schema)")
        assert present(peer, "unpublished") is None and revision(peer) == before
        peer.executescript("""
            CREATE TRIGGER wrong_revision AFTER INSERT ON flows_runs BEGIN
              UPDATE flows_run_source SET revision = revision + 1 WHERE singleton = 1;
              INSERT INTO flows_run_changes SELECT NEW.run_id, revision, 1 FROM flows_run_source;
            END;
        """)
        create(db, "wrong", error="RunStoreError: persistence_failed (schema)")
        assert present(peer, "wrong") is None and revision(peer) == before
        assert peer.execute("SELECT count(*) FROM flows_run_changes WHERE run_id = 'wrong'").fetchone() == (0,)
        peer.execute("UPDATE flows_run_source SET revision = 9007199254740991 WHERE singleton = 1")
        peer.commit()
        create(db, "exhausted", error="RunStoreError: persistence_failed (schema)")
        assert present(peer, "exhausted") is None

    legacy = root / "legacy.sqlite"
    with closing(sqlite3.connect(legacy)) as peer:
        peer.executescript(initial)
        create(legacy, "legacy", error="RunStoreError: persistence_failed")
        assert peer.execute("SELECT count(*) FROM flows_runs").fetchone() == (0,)

    missing = root / "missing.sqlite"
    create(missing, "not-created", error="RunStoreError: persistence_failed")
    assert not missing.exists()

print("Durable run create passed commit, revision, WAL, rollback, lineage contention, and input-boundary fixtures.")
