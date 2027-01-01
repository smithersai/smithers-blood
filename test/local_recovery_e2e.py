"""Exercise the installed inspection-only local client across independent processes."""

from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


binary = str(Path(sys.argv[1]).resolve())


class Checkout:
    def __init__(self, root):
        self.root = root
        self.repo = root / "sample"
        self.repo.mkdir()
        self.state = root / "state"
        self.db = self.state / "l2.sqlite"
        self.journal = self.state / "l1/l1.sqlite"
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(root), "LANG": "C",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
            "SMITHERS_CI_STATE_DIR": str(self.state), "BLOOD_JOBS": "1",
        }
        self.git("init", "-q", "--initial-branch=main")
        (self.repo / "package.json").write_text(json.dumps({
            "name": "sample", "scripts": {"test": "echo unexpected > ran-user-code"},
        }))
        self.tip = self.commit("base")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
             "-c", "core.hooksPath=/dev/null", *args], cwd=self.repo, env=self.env,
        ).decode().strip()

    def commit(self, text):
        (self.repo / "source.ts").write_text(f"export const value = {json.dumps(text)}\n")
        self.git("add", ".")
        self.git("commit", "-qm", text)
        self.tip = self.git("rev-parse", "HEAD")
        return self.tip

    def run(self, *args, code=0, data=b""):
        result = subprocess.run([binary, *args, "--json"], input=data, capture_output=True,
                                cwd=self.repo, env=self.env, timeout=45)
        assert result.returncode == code, (args, result.returncode, result.stdout[:320], result.stderr[:320])
        assert not (self.repo / "ran-user-code").exists()
        if result.stderr:
            assert code == 4 and not result.stdout, result
            return result.stderr.decode()
        return json.loads(result.stdout)


def distinct_lines(c):
    main = c.run("attach", "--line", "main", "--key", "same-key")
    other = c.run("attach", "--line", "other", "--key", "same-key")
    assert main["id"] != other["id"]
    for line, op, foreign in (("main", main, other), ("other", other, main)):
        assert op["state"] == "done" and op["oid"] == c.tip
        assert c.run("op", "--line", line, "--key", "same-key") == op
        assert c.run("op", foreign["id"], "--line", line, code=3)["code"] == "missing"
        assert c.run("attach", "--line", line, "--key", "same-key") == op
    with closing(sqlite3.connect(c.db)) as reader:
        rows = reader.execute("SELECT line,operation_id,operation FROM l2_factory_request ORDER BY line").fetchall()
        assert [(name, id_, json.loads(op)) for name, id_, op in rows] == [
            ("main", main["id"], main), ("other", other["id"], other),
        ]


def missing_decision(c):
    c.run("attach", "--key", "base")
    with closing(sqlite3.connect(c.journal)) as writer, writer:
        assert writer.execute("UPDATE l1_step SET decision=NULL WHERE decision IS NOT NULL").rowcount == 1
    refusal = c.run("sync", "--key", "must-not-succeed", code=4)
    assert isinstance(refusal, str) and "journal" in refusal.lower()


def kill_during_job(c, *args):
    worker = subprocess.Popen([binary, *args, "--json"], stdin=subprocess.DEVNULL, cwd=c.repo,
                              env=c.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        cutoff = time.monotonic() + 25
        while worker.poll() is None and time.monotonic() < cutoff:
            if c.db.exists():
                with closing(sqlite3.connect(f"{c.db.as_uri()}?mode=ro", uri=True, timeout=1)) as read:
                    try:
                        row = read.execute(
                            "SELECT operation_id, operation FROM l2_factory_request "
                            "WHERE idempotency_key = ? AND json_extract(operation,'$.state')='running'",
                            (args[-1],),
                        ).fetchone()
                    except sqlite3.OperationalError as error:
                        if "no such table" not in str(error):
                            raise
                        row = None
                    if row:
                        worker.send_signal(signal.SIGSTOP)
                        assert "retry" in c.run(*args, code=4).lower()
                        worker.kill()
                        worker.wait(timeout=5)
                        assert worker.returncode == -signal.SIGKILL
                        return json.loads(row[1])
            time.sleep(0.002)
        raise AssertionError("did not observe a committed running operation")
    finally:
        if worker.poll() is None:
            worker.kill()
        worker.communicate(timeout=5)


def interrupted_attach(c):
    for index in range(4):
        target = c.commit(f"v{index}")
    args = ("attach", "--history", "3", "--key", "interrupted")
    op = kill_during_job(c, *args)
    c.commit("later")
    assert c.run("op", op["id"])["state"] == "running"
    recovered = c.run(*args)
    assert recovered["id"] == op["id"] and recovered["state"] == "done" and recovered["oid"] == target, recovered
    assert c.run(*args) == recovered
    assert c.run("status")["unsafeHead"] == target
    assert c.run("sync", "--key", "later")["oid"] == c.tip


def events(c):
    with closing(sqlite3.connect(c.db)) as db:
        return [json.loads(body) for body, in db.execute("SELECT body FROM l2_factory_event ORDER BY seq")]


def decisions(c):
    with closing(sqlite3.connect(c.journal)) as db:
        return [json.loads(row)["oid"] for row, in db.execute("SELECT decision FROM l1_step ORDER BY seq")]


def facts(c):
    with closing(sqlite3.connect(c.db)) as db:
        return json.loads(db.execute("SELECT facts FROM l2_factory_local").fetchone()[0])


def interrupt_on_event(c, predicate, *args):
    # An abort is deterministic even on a fast machine. Roll back just one
    # L2 transaction, leaving the already committed work in the other DB.
    with closing(sqlite3.connect(c.db)) as db, db:
        db.execute(f"""CREATE TRIGGER storage_fault BEFORE INSERT ON l2_factory_event
                       WHEN {predicate}
                       BEGIN SELECT RAISE(ABORT,'deliberate storage fault'); END""")
    error = c.run(*args, code=4)
    assert isinstance(error, str) and "database" in error and "deliberate" not in error
    with closing(sqlite3.connect(c.db)) as db, db:
        db.execute("DROP TRIGGER storage_fault")


def exactly_once(c, op):
    records = events(c)
    states = [e["data"]["state"] for e in records
              if e["type"] == "operation.changed" and e["data"]["id"] == op["id"]]
    assert states == ["accepted", "running", op["state"]], states
    assert "pending" not in facts(c)
    assert c.run("op", op["id"]) == op


def between_commits(c):
    base = c.tip
    c.run("attach", "--key", "base")
    one = c.commit("first sync revision")
    two = c.commit("second sync revision")
    target = c.commit("third sync revision")
    args = ("sync", "--key", "watch-cursor")
    interrupt_on_event(c, "NEW.type='sync.progress' AND json_extract(NEW.body,'$.data.done')=2", *args)
    pending = facts(c)["pending"]
    assert pending["base"] == base and pending["target"] == target and pending["done"] == 1
    assert pending["next"] == {"oid": two, "total": 3, "boundary": None}
    assert decisions(c) == [base, one, two]
    assert c.run("op", pending["operation"])["state"] == "running"
    c.commit("after interruption")
    op = c.run(*args)
    assert op["id"] == pending["operation"] and op["oid"] == target and op["state"] == "done"
    assert decisions(c) == [base, one, two, target]
    sync = [e["data"] for e in events(c) if e["type"] == "sync.progress"]
    assert sync[1:] == [{"done": i, "gap": 3 - i, "total": 3} for i in range(1, 4)], sync
    assert [e["data"]["oid"] for e in events(c) if e["type"] == "head.unsafe"] == decisions(c)
    before = events(c)
    assert c.run(*args) == op and events(c) == before
    exactly_once(c, op)


def missing_response(c):
    c.run("attach")
    target = c.commit("settled before response")
    # The failure happens after the last projected commit. The CLI caller
    # did not retain the generated key when the process failed.
    interrupt_on_event(c, "NEW.type='operation.changed' AND json_extract(NEW.body,'$.data.state')='done'", "sync")
    pending = facts(c)["pending"]
    assert pending["target"] == target and pending["done"] == 1
    retry = c.run("sync")
    assert retry["id"] == pending["operation"] and retry["oid"] == target
    assert decisions(c).count(target) == 1
    exactly_once(c, retry)


def accepted_only(c):
    c.run("status", code=3)
    target = c.tip
    args = ("attach", "--history", "1", "--key", "acceptance")
    interrupt_on_event(c, "NEW.type='operation.changed' AND json_extract(NEW.body,'$.data.state')='running'", *args)
    envelope = facts(c)
    assert str(c.root) not in json.dumps(envelope)
    saved = envelope["pending"]
    assert saved["target"] == target and saved["done"] == 0
    assert c.run("op", saved["operation"])["state"] == "accepted"
    assert c.run("attach", "--history", "all", "--key", "acceptance", code=1)["code"] == "conflict"
    assert "retry" in c.run("attach", "--key", "fresh", code=4).lower()
    assert decisions(c) == [] and facts(c) == envelope
    c.commit("moved after acceptance")
    done = c.run(*args)
    assert done["id"] == saved["operation"] and done["oid"] == target
    assert decisions(c) == [target]
    exactly_once(c, done)


def expiry_and_aliases(c):
    args = ("attach", "--key", "again", "--line", "topic/one")
    first = c.run(*args)
    assert c.run(*args) == first
    assert "retry" in c.run("status", "--line", "topic-one", code=4).lower()
    with closing(sqlite3.connect(c.db)) as db, db:
        assert db.execute("UPDATE l2_factory_request SET created_at=0").rowcount == 1
    second = c.run(*args)
    assert second["id"] != first["id"] and c.run(*args) == second
    assert c.run("op", first["id"], "--line", "topic/one", code=3)["code"] == "missing"
    with closing(sqlite3.connect(c.db)) as db:
        assert db.execute("SELECT operation_id FROM l2_factory_request").fetchall() == [(second["id"],)]


def changed_decision(c):
    c.run("attach", "--key", "base")
    with closing(sqlite3.connect(c.journal)) as db, db:
        # Valid JSON, correct decision id and oid, different body.
        assert db.execute("""UPDATE l1_step SET decision=json_set(decision, '$.features', ?)
                             WHERE decision IS NOT NULL""", ("0" * 64,)).rowcount == 1
    error = c.run("sync", "--key", "corrupt", code=4)
    assert "journal" in error.lower()


def concurrent_settings(c):
    c.run("attach", "--key", "base")
    lock, = c.state.glob("worker-*.lock")
    with lock.open("rb") as worker:
        # A settings peer is between opening the line and its SQLite write.
        # Peers must reach revision and key checks, but a sync cannot start.
        fcntl.flock(worker, fcntl.LOCK_SH | fcntl.LOCK_NB)
        args = ("settings", "set", "--cold-hours", "11", "--rev", "0", "--key", "one")
        saved = c.run(*args)
        assert c.run(*args) == saved
        stale = c.run(*args[:-1], "two", code=4)
        assert stale["code"] == "stale" and stale["currentRev"] == 1
        assert "retry" in c.run("sync", "--key", "later", code=4).lower()
    assert c.run("sync", "--key", "later")["state"] == "done"


def terminal_retries(c):
    original = c.run("attach", "--key", "base")
    config = ("settings", "set", "--cold-hours", "11", "--key", "configuration")
    saved = c.run(*config)
    assert c.run(*config) == saved
    assert c.run(*config, "--rev", "1", code=1)["code"] == "conflict"
    text = "private 🩸 hint"
    hint = ("hint", "--stdin", "--key", "guidance")
    written = c.run(*hint, data=text.encode())
    before = events(c)
    assert c.run(*hint, data=text.encode()) == written
    assert c.run(*hint, data=b"other", code=1)["code"] == "conflict"
    assert c.run(*config) == saved
    assert c.run("attach", "--key", "base") == original
    assert before == events(c)
    assert text not in json.dumps([before, facts(c)], ensure_ascii=False)
    assert c.run("settings")["rev"] == 2
    detach = ("detach", "--key", "close")
    done = c.run(*detach)
    assert c.run(*detach) == done
    assert c.run("sync", code=3)["code"] == "missing"
    assert c.run("status")["phase"] == "detached"


def rewritten_during_recovery(c):
    base = c.tip
    c.run("attach")
    one = c.commit("recorded in journal")
    c.commit("target")
    args = ("sync", "--key", "rewrite")
    interrupt_on_event(c, "NEW.type='sync.progress'", *args)
    assert decisions(c) == [base, one]
    c.git("checkout", "-q", "--detach", base)
    blocked = c.run(*args, "--line", "main", code=3)
    assert blocked["state"] == "blocked" and blocked["issue"]["code"] == "history_rewritten"
    assert c.run(*args, "--line", "main", code=3) == blocked
    assert c.run("status", "--line", "main")["unsafeHead"] == one
    assert [e["data"]["oid"] for e in events(c) if e["type"] == "head.unsafe"] == [base, one]
    assert facts(c)["sync"]["gap"] == 1
    exactly_once_for_line = [e["data"]["state"] for e in events(c) if
                             e["type"] == "operation.changed" and e["data"]["id"] == blocked["id"]]
    assert exactly_once_for_line == ["accepted", "running", "blocked"]
    c.git("checkout", "-q", "main")
    assert c.run("sync", "--key", "after-rewrite")["oid"] == c.tip
    assert decisions(c) == [base, one, c.tip]


def different_checkout(c):
    args = ("attach", "--key", "same-key")
    own = c.run(*args)
    other = c.root / "other"
    other.mkdir()
    foreign = Checkout(other)
    foreign.env["SMITHERS_CI_STATE_DIR"] = str(c.state)
    assert "retry" in foreign.run("op", own["id"], code=4).lower()
    assert "retry" in foreign.run(*args, code=4).lower()
    assert c.run(*args) == own
    lock, = c.state.glob("worker-*.lock")
    lock.unlink()
    unrelated = c.root / "outside"
    unrelated.write_text("preserve me")
    lock.symlink_to(unrelated)
    assert "invalid" in c.run("sync", code=4).lower()
    assert unrelated.read_text() == "preserve me"


if __name__ == "__main__":
    for case in (distinct_lines, interrupted_attach, missing_decision, between_commits,
                 missing_response, accepted_only, expiry_and_aliases, changed_decision,
                 concurrent_settings, terminal_retries, rewritten_during_recovery, different_checkout):
        if len(sys.argv) > 2 and case.__name__ not in sys.argv[2:]:
            continue
        with tempfile.TemporaryDirectory(prefix="smithers-recovery-") as folder:
            case(Checkout(Path(folder).resolve()))
        print(f"ok: {case.__name__}")
