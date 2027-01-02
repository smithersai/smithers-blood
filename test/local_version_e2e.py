"""Open private local stores across versions using the installed CLI and optional trusted host."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
trusted = Path(sys.argv[2]).resolve(strict=True) if len(sys.argv) > 2 else None
current = 2
future = 2147483647
with tempfile.TemporaryDirectory(prefix="bloody-upgrade-") as temp:
    root = Path(temp).resolve()
    repo = root / "example"
    state = root / "store"
    repo.mkdir()
    state.mkdir(mode=0o700)
    db = state / "l2.sqlite"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), LANG="C", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, SMITHERS_CI_STATE_DIR=str(state))

    def git(*args):
        subprocess.run(["git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
                        "-c", "core.hooksPath=/dev/null", *args], cwd=repo, env=env, check=True, timeout=20)

    def invoke(*args, code=0, engine=binary):
        result = subprocess.run([engine, *args], cwd=repo, env=env, input=b"", capture_output=True, timeout=45)
        assert result.returncode == code, (args, result.returncode, result.stderr[:200])
        if code:
            assert not result.stdout, args
            return result.stderr.decode()
        assert not result.stderr, (args, result.stderr[:200])
        return json.loads(result.stdout)

    def snapshot():
        return {f.name: (f.read_bytes(), f.stat().st_mtime_ns) for f in state.glob("l2.sqlite*")}

    def refuses(*args, engine=binary, detail=f"schema version {future} is newer than supported version {current}"):
        before = snapshot()
        error = invoke(*args, code=4, engine=engine)
        assert detail in error, (args, error[:200])
        assert snapshot() == before, args

    git("init", "-q", "--initial-branch=main")
    (repo / "package.json").write_text('{"name":"sample","scripts":{"test":"echo ran > unexpected"}}')
    git("add", ".")
    git("commit", "-qm", "initial")
    op = invoke("attach", "--history", "1", "--key", "persist", "--json")
    assert op["state"] == "done"
    status = invoke("status", "--json")
    with closing(sqlite3.connect(db)) as cx:
        assert cx.execute("pragma user_version").fetchone() == (current,)
        [(raw,)] = cx.execute("SELECT facts FROM l2_factory_local").fetchall()
    facts = json.loads(raw)
    observed = facts["observed"]
    position = observed.pop("position")
    journal = state / "l1" / "l1.sqlite"
    with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True)) as cx:
        [(step, digest)] = cx.execute("SELECT seq, digest FROM l1_line WHERE lineage=?",
                                     (observed["lineage"],)).fetchall()
    assert step > 0 and position == {"step": step, "digest": digest}

    # Reconstruct the old layout in this disposable fixture. As in e33665fb,
    # the observation predates position and contains no repair evidence.
    assert set(observed) == {"lineage", "seq", "chain"}
    assert set(facts) == {"sync", "blockers", "decided", "updatedAt", "observed", "origin"}
    legacy = json.dumps(facts, separators=(",", ":"))

    def rows(cx):
        tables = ("line", "request", "event", "local", "local_cursor", "measurement")
        return [cx.execute(f"SELECT * FROM l2_factory_{table} ORDER BY rowid").fetchall() for table in tables]

    for version in (1, 0):
        with closing(sqlite3.connect(db)) as cx:
            cx.execute("UPDATE l2_factory_local SET facts=?", (legacy,))
            cx.execute(f"pragma user_version={version}")
            cx.commit()
            before = rows(cx)
        restored = invoke("status", "--json")
        assert all(restored[k] == status[k] for k in ("seq", "unsafeHead", "safeHead", "epoch"))
        assert invoke("op", "--key", "persist", "--json") == op
        with closing(sqlite3.connect(db)) as cx:
            assert cx.execute("pragma user_version").fetchone() == (current,)
            assert rows(cx) == before, version
    with closing(sqlite3.connect(db)) as cx:
        assert cx.execute("pragma journal_mode=DELETE").fetchone()[0] == "delete"
        cx.execute(f"pragma user_version={future}")
    for args in [("status",), ("inspect", "--json"), ("sync", "--key", "future"),
                 ("check", "--unsafe"), ("mcp", "--factory")]:
        refuses(*args)
    if trusted:
        refuses("check", "--unsafe", "--key", "future", engine=trusted)
    # Commit the new version to a live WAL over a current, checkpointed base.
    with closing(sqlite3.connect(db)) as cx:
        cx.execute(f"pragma user_version={current}")
        assert cx.execute("pragma journal_mode=WAL").fetchone()[0] == "wal"
        cx.execute("pragma wal_autocheckpoint=0")
        cx.execute(f"pragma user_version={future}")
        assert int.from_bytes(db.read_bytes()[60:64], "big") == current
        assert Path(str(db) + "-wal").stat().st_size > 0
        # A live SQLite reader can adjust lock bytes in the shared index.
        before = snapshot()
        error = invoke("status", "--json", code=4)
        assert f"schema version {future} is newer than supported version {current}" in error, error[:200]
        after = snapshot()
        assert set(after) == set(before)
        for name in ("l2.sqlite", "l2.sqlite-wal"):
            assert before[name] == after[name], name
        detached = root / "detached"
        detached.mkdir(mode=0o700)
        for name in ("l2.sqlite", "l2.sqlite-wal"):
            (detached / name).write_bytes(before[name][0])
        env["SMITHERS_CI_STATE_DIR"] = str(detached)
        state = detached
        refuses("status", detail="complete SQLite")
        assert not (detached / "l2.sqlite-shm").exists()
    assert not (repo / "unexpected").exists()
print("Verified v2 journal position, v1 and unstamped upgrades, future DELETE and WAL refusal, detached WAL safety")
