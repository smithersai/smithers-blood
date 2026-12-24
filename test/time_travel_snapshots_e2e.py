"""Exercise stable frame coordinates and native time-travel migration."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def run(args, value=None, *, error=None):
    reply = subprocess.run([binary, *args], input=json.dumps(value).encode() if value is not None else None,
                           capture_output=True, timeout=30)
    if error is not None:
        assert reply.returncode == 1 and not reply.stdout and reply.stderr.startswith(error.encode()), reply
        return
    assert reply.returncode == 0 and not reply.stderr, reply
    return json.loads(reply.stdout)


def anchor(seq, lineage="origin", run_="run", **fields):
    return {"runId": run_, "frame": {"lineageId": lineage, "seq": seq}, "changeId": f"change-{seq}", **fields}


with tempfile.TemporaryDirectory(prefix="blood-travel-snapshot-") as directory:
    db = Path(directory) / "state.sqlite"
    migrate = ["database", "migrate", "--state", db, "--json"]
    assert len(run(migrate)) == 28
    travel = [*migrate, "--time-travel"]

    # No new schema or migration receipts may survive a failed last write.
    with sqlite3.connect(db) as sql:
        sql.executescript("""
            CREATE TRIGGER reject_travel BEFORE INSERT ON flows_migrations
            WHEN NEW.migration_id=5007 BEGIN SELECT RAISE(ABORT,'simulated final receipt failure'); END;
        """)
    run(travel, error="migration_sqlite")
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT count(*) FROM flows_migrations WHERE migration_id>=5000").fetchone() == (0,)
        assert sql.execute("SELECT count(*) FROM sqlite_schema WHERE name LIKE 'flows_time_travel_%'").fetchone() == (0,)
        sql.execute("DROP TRIGGER reject_travel")
    assert [record["id"] for record in run(travel)] == list(range(5001, 5008))
    assert run(travel) == [] and run(migrate) == []

    def snapshots(verb, data, **options):
        return run(["time-travel", verb, "--state", db, "--json"], data, **options)

    def latest(run_="run"):
        return snapshots("snapshots", {"runId": run_})

    def at(seq, lineage="origin", run_="run", **options):
        return snapshots("snapshot-at", {"runId": run_, "frame": {"lineageId": lineage, "seq": seq}}, **options)

    first = anchor(1, operationId="op-first", planDigest="key1_example")
    replaced = anchor(3)
    second = anchor(3, operationId="op-before", planDigest="key1_old")
    separate = anchor(3, "雪")
    other = anchor(6, "origin", "other")
    assert at(0) is None and latest() == []
    assert snapshots("record-snapshots", [first, second, separate, other, replaced]) == 5
    assert at(0) is None and at(1) == first and at(2) == first and at(3) == replaced
    assert at(9007199254740991) == replaced and at(0, "雪") is None
    assert at(9007199254740992, error="invalid_frame\n") is None
    assert latest() == [replaced, separate] and latest("other") == [other]
    assert latest("missing") == []

    # Readers skip uncommitted anchors and a writer failure rolls back every
    # previous member of its batch.
    with sqlite3.connect(db) as sql:
        sql.execute("PRAGMA journal_mode = WAL")
        sql.execute("UPDATE flows_time_travel_snapshots SET change_id='uncommitted' WHERE run_id='run' AND seq=3")
        assert at(3) == replaced
        sql.rollback()
        sql.executescript("""
            CREATE TRIGGER anchor_fault BEFORE INSERT ON flows_time_travel_snapshots
            WHEN NEW.seq=5 BEGIN SELECT RAISE(ABORT,'simulated batch failure'); END;
        """)
    snapshots("record-snapshots", [anchor(4), anchor(5)], error="persistence_failed\n")
    assert at(5) == replaced
    snapshots("record-snapshots", [anchor(4), anchor(6, operationId="")], error="invalid_snapshot\n")
    assert at(6) == replaced

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(lambda seq: snapshots("record-snapshots", [anchor(seq, "concurrent")]), range(10, 18))) == [1] * 8
    assert at(90, "concurrent") == anchor(17, "concurrent")

    # The old archive had no generation column. Preserve old events under
    # generation zero, and keep current history's generation distinct.
    with sqlite3.connect(db) as sql:
        sql.executescript("""
            DROP TABLE flows_time_travel_archive;
            CREATE TABLE flows_time_travel_archive (run_id TEXT, seq INTEGER, event_id TEXT, source_id TEXT,
              source_seq INTEGER, emitted_at_ms INTEGER, event_type TEXT, payload_json TEXT,
              meta_json TEXT, archived_at_ms INTEGER, PRIMARY KEY (run_id, seq));
            INSERT INTO flows_time_travel_archive VALUES ('ancient',5,'old','producer',0,1,'log','1','{}',2);
            DELETE FROM flows_migrations WHERE migration_id>=5002;
        """)
    assert [entry["id"] for entry in run(travel)] == list(range(5002, 5008))
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT run_id,generation,seq,payload_json FROM flows_time_travel_archive").fetchall() == [
            ("ancient", 0, 5, "1"),
        ]
        assert sql.execute("SELECT generation,after_seq FROM flows_journal_generations WHERE run_id='ancient'").fetchall() == [
            (1, -1),
        ]
        assert sql.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert at(3) == replaced

print("Time-travel snapshots passed inclusive coordinates, concurrent writes, batch rollback, and archive upgrade.")
