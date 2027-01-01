"""Exercise a compiled Blood policy in an isolated fixture repository."""
from contextlib import closing
import json
import sqlite3
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def isolated(root):
    return {
        "HOME": str(root), "PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Bloody Smithers", "GIT_COMMITTER_NAME": "Bloody Smithers",
        "GIT_AUTHOR_EMAIL": "ci@example.invalid", "GIT_COMMITTER_EMAIL": "ci@example.invalid",
        "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
        "SMITHERS_CI_STATE_DIR": str(root / "state"),
    }


def git(repo, env, *args):
    return subprocess.check_output(
        ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgSign=false", *args],
        cwd=repo, env=env, timeout=20,
    ).decode().strip()


def commit(repo, env, value, message):
    (repo / "actual.txt").write_text(value)
    git(repo, env, "add", "actual.txt", "expected.txt", "package.json")
    git(repo, env, "commit", "--quiet", "-m", message)
    return git(repo, env, "rev-parse", "HEAD")


def begin(repo, env):
    repo.mkdir()
    git(repo, env, "init", "--quiet", "--template=", "--initial-branch=main", "--object-format=sha1")
    (repo / "package.json").write_text('{"scripts":{"test":"/usr/bin/cmp -s expected.txt actual.txt"}}')
    (repo / "expected.txt").write_text("expected\n")
    return commit(repo, env, "expected\n", "matching fixture")


def exercise(binary, root, fault=None):
    env = isolated(root)
    repo = root / "comparison"
    green = begin(repo, env)
    assert green == "1ef81a961b21dffb58c12874ff33367c15d0b733", green

    def cli(*args, code=0, machine=True):
        run = subprocess.run(
            [binary, *args, *(["--json"] if machine else [])], cwd=repo, env=env,
            capture_output=True, timeout=45, text=True,
        )
        assert run.returncode == code, (args, run.returncode, run.stdout[:600], run.stderr[:200])
        if not machine:
            return run.stdout
        assert not run.stderr, run.stderr[:200]
        return json.loads(run.stdout)

    state = root / "state"

    def receipts():
        return {p.name: p.read_bytes() for p in (state / "receipts").glob("receipt-*.json")}

    attached = cli("attach", "--history", "1", "--key", "initial")
    assert attached["state"] == "done" and attached["oid"] == green
    assert cli("status")["safeHead"] is None
    assert cli("check", code=3)["revision"]["verification"] == "not_requested"
    assert not receipts()
    if fault:
        # Stop between the two durable writes. The original request may
        # have produced evidence, so recovery must never run it again.
        db = state / "l2.sqlite"
        if fault == "sync.progress":
            target = commit(repo, env, "different\n", "failing fixture")
            args = ("check", "--unsafe", "--key", "interrupted")
        else:
            target = green
            args = ("verify", "--key", "interrupted")
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute(f"""CREATE TRIGGER inject BEFORE INSERT ON l2_factory_event
                WHEN NEW.type='{fault}' BEGIN SELECT RAISE(ABORT, 'fixture failure'); END""")
        error = subprocess.run([binary, *args], cwd=repo, env=env, capture_output=True, timeout=45)
        assert error.returncode == 4 and b"fixture failure" not in error.stderr, error
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("DROP TRIGGER inject")
        before = receipts()
        assert len(before) == (1 if fault == "head.safe" else 0)
        running = cli("op", "--key", "interrupted")
        assert running["state"] == "running"
        # The new tip has no authority to replace the interrupted request.
        commit(repo, env, "later\n", "moved after interruption")
        stopped = cli("verify", code=4) if fault == "head.safe" else cli(*args, code=4)
        assert stopped["id"] == running["id"] and stopped["oid"] == target
        assert stopped["state"] == "unknown" and stopped["issue"]["code"] == "interrupted"
        assert stopped["proof"] is None and cli("op", "--key", "interrupted", code=4) == stopped
        assert receipts() == before
        history = cli("watch", "--after", "0", "--once")["items"]
        heads = [e["data"]["oid"] for e in history if e["type"] == "head.unsafe"]
        assert heads == ([green, target] if target != green else [green]), heads
        assert not any(e["type"] == "head.safe" for e in history)
        status = cli("status")
        assert status["safeHead"] is None and status["unsafeHead"] == target, status
        print("Recovered", fault, "without re-execution, silent promotion or lost decisions.")
        return
    # An MCP run grant can request verification. It cannot install the
    # executable's private policy on that transport.
    envelope = dict(jsonrpc="2.0", id=1, method="tools/call", params={
        "name": "ci_verify", "arguments": {"key": "mcp", "rev": 0, "oid": green},
    })
    response = subprocess.run(
        [binary, "mcp", "--factory", "--allow-run"], input=json.dumps(envelope) + "\n",
        capture_output=True, text=True, timeout=30, check=True, cwd=repo, env=env,
    )
    assert json.loads(response.stdout)["id"] == 1
    events = cli("watch", "--after", "0", "--once")["items"]
    mcp = [e["data"] for e in events if e["type"] == "operation.changed" and e["data"]["key"] == "mcp"]
    assert mcp and mcp[-1]["issue"]["code"] == "build_unavailable" and not receipts(), mcp
    # Neither the working copy nor an untracked file may provide an input.
    (repo / "actual.txt").write_text("dirty\n")
    (repo / "scratch").write_text("local\n")
    before = git(repo, env, "status", "--porcelain")
    probe = ("check", "--unsafe", "--key", "trial")
    first = cli(*probe)
    operation, revision = first["operation"], first["revision"]
    assert operation["state"] == "done" and revision["oid"] == green
    assert operation["proof"] == revision["proof"] and operation["proof"]["oid"] == green
    check = revision["checks"]["items"][0]
    assert check["status"] == "passed_fresh" and check["attempts"][0]["status"] == "pass", check
    assert cli("status")["safeHead"] is None
    files = receipts()
    assert len(files) == 1 and json.loads(next(iter(files.values())))["exit"] == 0
    assert cli(*probe) == first and cli("op", "--key", "trial") == operation
    assert "never a safe proof" in cli(*probe, machine=False)
    assert cli("verify", "--key", "trial", code=1)["code"] == "conflict"
    assert receipts() == files and git(repo, env, "status", "--porcelain") == before
    assert (repo / "actual.txt").read_text() == "dirty\n"
    print("1. Speculative comparison passed on committed bytes. Safe head remains empty.")
    warm = ("verify", "--wait", "--key", "promote")
    verified = cli(*warm)
    assert verified["state"] == "done" and verified["proof"]["oid"] == green
    assert verified["proof"]["id"] != operation["proof"]["id"]
    assert cli(*warm) == verified and len(receipts()) == 2
    assert cli("status")["safeHead"] == verified["proof"]
    print("2. Separate verification advanced only the local safe head to", green[:12])
    red = commit(repo, env, "different\n", "failing fixture")
    assert red == "f303368bc352e2ff9106b288e2b88443dbd6fecb", red
    # No explicit sync. The trusted check must resolve checkout HEAD and
    # fold the new commit before measuring, even with an older managed tip.
    assert cli("status")["unsafeHead"] == green
    reject = ("check", "--unsafe", "--key", "red")
    failed = cli(*reject, code=1)
    assert failed["state"] == "failed" and failed["oid"] == red and failed["proof"] is None
    assert failed["issue"]["code"] == "failed_check" and failed["repair"] is None
    status = cli("status")
    assert status["safeHead"] == verified["proof"] and status["unsafeHead"] == red, status
    revised = cli("inspect")
    assert revised["verification"] == "failed" and revised["proof"] is None
    assert revised["checks"]["items"][0]["attempts"][0]["status"] == "fail"
    assert cli(*reject, code=1) == failed and cli("status")["seq"] == status["seq"]
    files = receipts()
    assert sorted(json.loads(value)["exit"] for value in files.values()) == [0, 0, 1]
    print("3. The next commit failed a real comparison. The previous safe head survived.")
    # The approval is scoped to two known objects. No unrecognized job,
    # changed script, cold request or retry can add a fourth receipt.
    assert cli("verify", "--cold", "--key", "cold", code=3)["issue"]["code"] == "not_approved"
    (repo / "package.json").write_text('{"scripts":{"test":"touch unexpected"}}')
    other = commit(repo, env, "expected\n", "outside compiled policy")
    unknown = cli("check", "--unsafe", "--key", "unapproved", code=3)
    assert unknown["oid"] == other and unknown["issue"]["code"] == "not_approved"
    assert not (repo / "unexpected").exists() and (repo / "scratch").read_text() == "local\n"
    assert not list(state.glob("git-*")) and not list(state.glob("measure-*"))
    assert receipts() == files
    history = cli("watch", "--after", "0", "--once")["items"]
    assert [e["seq"] for e in history] == list(range(1, len(history) + 1))
    assert [e["data"] for e in history if e["type"] == "head.safe"] == [verified["proof"]]
    assert cli("status")["safeHead"] == verified["proof"]
    print("4. Replays preserved all three receipts. A changed script was refused.")


if __name__ == "__main__":
    for fault in [None, "sync.progress", "head.safe"]:
        with tempfile.TemporaryDirectory(prefix="bloody-check-") as folder:
            exercise(Path(sys.argv[1]).resolve(strict=True), Path(folder).resolve(), fault)
