"""Read committed Smithers run rows from isolated legacy and modern SQLite databases."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
schema = Path(__file__).with_name("fixtures").joinpath("run_store_v1001.sql").read_text()
secret = "never expose the scoped fixture payload"


def invoke(database, args, error=None, code=1):
    result = subprocess.run(
        [binary, "runs", *args, "--state", database, "--json"], capture_output=True, timeout=7,
    )
    assert secret.encode() not in result.stdout + result.stderr, result
    if error is None:
        assert result.returncode == 0 and not result.stderr, (result.returncode, result.stderr)
        return json.loads(result.stdout)
    assert result.returncode == code and not result.stdout, result
    assert result.stderr.decode().startswith(error), result.stderr
    return None


def insert(conn, run_id, created, status="pending", other=None):
    values = {
        "run_id": run_id,
        "status": status,
        "created_at_ms": created,
        "state_json": json.dumps({"version": 1, "flowName": "workflow", "payload": {"private": secret}}),
    }
    values.update(other or {})
    cols = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    conn.execute(f"INSERT INTO flows_runs ({cols}) VALUES ({placeholders})", tuple(values.values()))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


with tempfile.TemporaryDirectory(prefix="smithers-blood-runs-") as directory:
    root = Path(directory).resolve()
    db = root / "engine.sqlite"
    with closing(sqlite3.connect(db)) as writer:
        writer.executescript(schema)
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        insert(writer, "a", 10, other={
            "claim_host_id": "claimhost", "claim_pid": 0, "claim_nonce": "claim-fence", "claimed_at_ms": 10,
        })
        insert(writer, "b", 10, "running", {
            "owner_host_id": "executor", "owner_pid": 42, "owner_nonce": "fence", "heartbeat_at_ms": 12,
            "started_at_ms": 11, "parent_run_id": "a",
        })
        unusual = "x' OR '1' = '1"
        insert(writer, unusual, 20, "completed", {"started_at_ms": 20, "finished_at_ms": 23, "parent_run_id": "a"})
        insert(writer, "child", 21, "suspended", {"parent_run_id": "a", "waiting_reason": "approval",
                                                "waiting_token": secret, "cancel_requested_at_ms": 24})
        writer.commit()

        wal = db.with_name(db.name + "-wal")
        before = {p: digest(p) for p in (db, wal)}
        assert invoke(db, ["count"]) == {"count": 4}
        assert invoke(db, ["get", "b"]) == {
            "runId": "b", "status": "running", "createdAtMs": 10, "startedAtMs": 11, "finishedAtMs": None,
            "owner": {"hostId": "executor", "pid": 42, "nonce": "fence"}, "heartbeatAtMs": 12,
            "claim": None, "claimedAtMs": None, "parentRunId": "a", "cancelRequestedAtMs": None,
            "lineageId": None, "roundOrdinal": None,
        }
        assert invoke(db, ["get", "a"])["claim"] == {"hostId": "claimhost", "pid": 0, "nonce": "claim-fence"}
        assert invoke(db, ["get", unusual])["runId"] == unusual
        assert invoke(db, ["get", "child"])["cancelRequestedAtMs"] == 24
        assert invoke(db, ["count", "--run-id", "x' OR 1=1 --"]) == {"count": 0}
        invoke(db, ["get", "missing"], "RunStoreError: not_found_row")

        page = invoke(db, ["list", "--sort", "oldest", "--limit", "1", "--since", "10", "--until", "10"])
        assert page["truncated"] and [row["runId"] for row in page["runs"]] == ["a"], page
        page = invoke(db, ["list", "--since", "10", "--until", "10", "--limit", "2"])
        assert not page["truncated"] and [row["runId"] for row in page["runs"]] == ["b", "a"], page
        assert invoke(db, ["count", "--parent", "a", "--since", "20", "--until", "21"]) == {"count": 2}
        assert invoke(db, ["count", "--status", "running", "--parent", "a", "--since", "10"]) == {"count": 1}
        assert invoke(db, ["list", "--status", "cancelled"]) == {"truncated": False, "runs": []}
        assert invoke(db, ["list", "--run-id", "b"])["runs"][0]["runId"] == "b"
        invoke(db, ["count", "--snapshot"], "RunStoreError: persistence_failed (snapshot)")
        assert all(digest(path) == before[path] for path in before), "reader changed the main or WAL bytes"

        writer.execute("BEGIN IMMEDIATE")
        insert(writer, "uncommitted", 22)
        assert invoke(db, ["count"]) == {"count": 4}
        invoke(db, ["get", "uncommitted"], "RunStoreError: not_found_row")
        writer.rollback()

        writer.execute("ALTER TABLE flows_runs ADD COLUMN lineage_id TEXT")
        writer.commit()
        invoke(db, ["get", "a"], "RunStoreError: decode_failed")
        writer.execute("ALTER TABLE flows_runs ADD COLUMN round_ordinal INTEGER")
        writer.execute("UPDATE flows_runs SET lineage_id='a', round_ordinal=1 WHERE run_id='b'")
        writer.execute("""ALTER TABLE flows_runs ADD COLUMN execution_flow TEXT
            GENERATED ALWAYS AS (json_extract(state_json, '$.flowName')) VIRTUAL""")
        writer.execute("CREATE INDEX flows_runs_listing_2 ON flows_runs (execution_flow, created_at_ms, run_id)")
        writer.commit()
        b = invoke(db, ["get", "b"])
        assert b["roundOrdinal"] == 1 and b["lineageId"] == "a"

        # Damage fixtures by bypassing the normal constraints. The decoder still
        # enforces the same contract when reading a copied or legacy database.
        writer.execute("PRAGMA ignore_check_constraints=ON")
        for name, clauses in [
            ("orphan-owner", {"owner_host_id": "stray"}),
            ("orphan-time", {"claimed_at_ms": 30}),
            ("live-without-owner", {"status": "running"}),
            ("non-live-owner", {"owner_host_id": "h", "owner_pid": 1, "owner_nonce": "n", "heartbeat_at_ms": 30}),
            ("fraction", {"created_at_ms": 2.5}),
            ("bad-integer", {"created_at_ms": 2**53}),
            ("bad-status", {"status": "future-status"}),
        ]:
            insert(writer, name, 30, other=clauses)
        too_wide = "🚀" * 513
        insert(writer, "wide-owner", 30, "running",
               {"owner_host_id": too_wide, "owner_pid": 1, "owner_nonce": "n", "heartbeat_at_ms": 30})
        writer.commit()
        for name in ["orphan-owner", "orphan-time", "live-without-owner", "non-live-owner",
                     "fraction", "bad-integer", "bad-status", "wide-owner"]:
            invoke(db, ["get", name], "RunStoreError: decode_failed")
        invoke(db, ["list", "--limit", "1"], "RunStoreError: decode_failed")

    # Only the presence of the first excluded row is needed for truncation.
    # Malformed metadata must still fail if requested inside the page.
    edge = root / "page.sqlite"
    with closing(sqlite3.connect(edge)) as writer:
        writer.executescript(schema)
        insert(writer, "first", 10)
        insert(writer, "last", 30)
        writer.execute("PRAGMA ignore_check_constraints=ON")
        insert(writer, "middle", 20, other={"claim_host_id": "orphan"})
        writer.commit()

    for order, expected in [("oldest", "first"), ("newest", "last")]:
        for mode in [[], ["--snapshot"]]:
            args = ["list", "--sort", order, *mode]
            page = invoke(edge, [*args, "--limit", "1"])
            assert page["truncated"] and [row["runId"] for row in page["runs"]] == [expected], page
            invoke(edge, [*args, "--limit", "2"], "RunStoreError: decode_failed")
            single = invoke(edge, [*args, "--limit", "1", "--run-id", expected])
            assert single == {"runs": page["runs"], "truncated": False}, single
        invoke(edge, ["count", "--sort", order], "Usage:", code=2)
    assert invoke(edge, ["count"]) == {"count": 3}

    for readonly in (False, True):
        offline = root / ("read-only-snapshot" if readonly else "offline")
        offline.mkdir()
        saved = offline / "engine ?#雪.sqlite"
        with closing(sqlite3.connect(saved)) as writer:
            writer.executescript(schema)
            assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
            insert(writer, "saved", 5)
            writer.commit()
        assert list(offline.iterdir()) == [saved]
        before = digest(saved)
        if readonly:
            offline.chmod(0o555)
        try:
            assert invoke(saved, ["get", "saved", "--snapshot"])["createdAtMs"] == 5
            assert invoke(saved, ["count", "--snapshot"]) == {"count": 1}
            doubled_slash = "/" + str(saved)
            assert invoke(doubled_slash, ["list", "--snapshot"])["runs"][0]["runId"] == "saved"
            assert digest(saved) == before and list(offline.iterdir()) == [saved]
            # The default reader retains SQLite locking and may require sidecars.
            ordinary = subprocess.run(
                [binary, "runs", "count", "--state", saved, "--json"], capture_output=True, timeout=7,
            )
            if ordinary.returncode == 0:
                assert ordinary.stderr == b"" and json.loads(ordinary.stdout) == {"count": 1}
            else:
                assert ordinary.returncode == 1 and not ordinary.stdout
                assert ordinary.stderr.startswith(b"RunStoreError: persistence_failed"), ordinary
            assert digest(saved) == before
            if readonly and os.geteuid() != 0:
                assert list(offline.iterdir()) == [saved]
        finally:
            offline.chmod(0o755)

    rollback = root / "rollback.sqlite"
    with closing(sqlite3.connect(rollback)) as writer:
        writer.executescript(schema)
        assert writer.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        for i in range(201):
            insert(writer, f"record-{i:03}", i)
        writer.execute("UPDATE flows_runs SET state_json=? WHERE run_id='record-200'",
                       ('"' + 'a' * (17 * 1024 * 1024) + '"',))
        writer.commit()
    before = digest(rollback)
    assert invoke(rollback, ["get", "record-200"])["createdAtMs"] == 200
    page = invoke(rollback, ["list", "--limit", "200"])
    assert page["truncated"] and len(page["runs"]) == 200 and page["runs"][0]["runId"] == "record-200"
    assert invoke(rollback, ["count"]) == {"count": 201}
    assert digest(rollback) == before
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = rollback.with_name(rollback.name + suffix)
        sidecar.touch()
        invoke(rollback, ["count", "--snapshot"], "RunStoreError: persistence_failed (snapshot)")
        sidecar.unlink()

    component = root / "linked"
    component.symlink_to(root, target_is_directory=True)
    invoke(component / rollback.name, ["count"], "RunStoreError: persistence_failed")
    alias = root / "alias.sqlite"
    alias.symlink_to(db)
    invoke(alias, ["count"], "RunStoreError: persistence_failed")
    pipe = root / "pipe"
    os.mkfifo(pipe)
    invoke(pipe, ["count"], "RunStoreError: persistence_failed (file_type)")
    missing = root / "missing.sqlite"
    invoke(missing, ["count"], "RunStoreError: persistence_failed (filesystem)")
    assert not missing.exists()
    fake = root / "fake.sqlite"
    with closing(sqlite3.connect(fake)) as writer:
        writer.execute("CREATE VIEW flows_runs AS SELECT 'bogus' AS run_id")
    invoke(fake, ["count"], "RunStoreError: persistence_failed (schema)")
    corrupt = root / "corrupt.sqlite"
    corrupt.write_bytes(secret.encode())
    invoke(corrupt, ["list"], "RunStoreError: persistence_failed")
    for args in [["list", "--limit", "201"], ["count", "--limit", "1"], ["list", "--since", "20", "--until", "10"],
                 ["list", "--since", "2026-01-01"], ["get", ""], ["list", "--status", "accepted"]]:
        invoke(db, args, "Usage:", code=2)

print("Native run inspection passed the pinned schema, WAL isolation, typed refusal, and state-redaction fixtures.")
