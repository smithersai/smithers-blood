"""Exercise native Jujutsu operations in temporary primary and secondary workspaces."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
jj = Path(sys.argv[2]).resolve()
base_env = {"JJ_CONFIG": "/dev/null", "LC_ALL": "C"}


def run_jj(cwd, *args):
    result = subprocess.run([jj, "--no-pager", "--color=never", "--config=user.name=\"Fixture\"",
                             "--config=user.email=\"fixture@example.test\"", *args], cwd=cwd, env=base_env,
                            capture_output=True, timeout=15)
    assert result.returncode == 0, result
    return result.stdout.decode()


def argv(method, cwd, *args, executable=jj):
    return [binary, "jj", method, "--repo", cwd, "--jj", executable, *args]


def call(method, cwd, *args, code=0, executable=jj):
    result = subprocess.run(argv(method, cwd, *args, executable=executable), capture_output=True, timeout=15)
    assert result.returncode == code, result
    assert not (result.stdout if code else result.stderr), result
    return json.loads(result.stderr if code else result.stdout)


with tempfile.TemporaryDirectory(prefix="blood-jj-") as directory:
    scratch = Path(directory).resolve()
    home = scratch / "config"
    home.mkdir()
    base_env.update({"HOME": str(home), "XDG_CONFIG_HOME": str(home)})
    repo = scratch / "workspace with trailing space "
    repo.mkdir()
    run_jj(repo, "git", "init", "--no-colocate")
    tracked = repo / "tracked.txt"
    tracked.write_text("before\n")
    (repo / "nested").mkdir()
    run_jj(repo, "describe", "-m", "fixture checkpoint")
    assert call("root", repo / "nested") == {"text": str(repo)}
    assert call("root", tracked) == {"text": str(repo)}
    root_op_before = run_jj(repo, "--ignore-working-copy", "op", "log", "-n1", "--no-graph", "-T", "id").strip()
    tracked.write_text("captured\n")
    capture = call("snapshot", repo)
    assert capture["operationId"] != root_op_before
    replay = run_jj(repo, "--ignore-working-copy", f"--at-op={capture['operationId']}",
                    "log", "-r", "@", "--no-graph", "-T", 'commit_id ++ "\\n" ++ change_id.short()').splitlines()
    assert replay == [capture["commitId"], capture["changeId"]]
    assert run_jj(repo, "--ignore-working-copy", "file", "show", "-r", capture["commitId"], "tracked.txt") == "captured\n"
    tracked.write_text("after\n")
    assert "tracked.txt" in call("status", repo)["text"]
    changed = call("snapshot", repo)
    assert changed["commitId"] != capture["commitId"] and changed["changeId"] == capture["changeId"]
    assert call("restore", repo, capture["commitId"]) is True
    assert tracked.read_text() == "captured\n"
    assert call("restore", repo, "not-a-revision", code=1)["code"] == "invalid_ref"
    assert call("restore", repo, "e" * 40, code=1)["code"] == "invalid_ref"
    assert tracked.read_text() == "captured\n"

    side = scratch / "independent-lane"
    run_jj(repo, "workspace", "add", "--name=independent", "-r", capture["commitId"], "--", str(side))
    assert call("root", side) == {"text": str(side)}
    assert call("snapshot", side)["changeId"] != capture["changeId"]

    store_lock = repo / ".jj/repo/smithers.lock"
    host = socket.gethostname()
    dead_pid = int(subprocess.check_output([sys.executable, "-c", "import os; print(os.getpid())"], timeout=10))
    store_lock.mkdir()
    owner = store_lock / f"{host}-{os.getpid()}-alive"
    stale_owner = store_lock / f"{host}-{dead_pid}-dead"
    owner.touch()
    stale_owner.touch()
    released_lock = scratch / "released-store-lock"
    with subprocess.Popen(argv("snapshot", side), stdout=subprocess.PIPE, stderr=subprocess.PIPE) as waiting:
        lane_lock = side / ".jj/smithers.lock"
        try:
            # Reaping the stale owner proves the snapshot encountered the held store lock.
            finish = time.monotonic() + 5
            while stale_owner.exists() and waiting.poll() is None and time.monotonic() < finish:
                time.sleep(0.02)
            assert lane_lock.is_dir() and owner.is_file() and waiting.poll() is None
            assert not stale_owner.exists(), "snapshot did not reach the held store lock"
            # Move the populated directory away atomically so cleanup cannot touch the new owner.
            store_lock.rename(released_lock)
            stdout, stderr = waiting.communicate(timeout=10)
            assert waiting.returncode == 0 and not stderr, (stdout, stderr)
            assert json.loads(stdout)["commitId"]
        finally:
            if waiting.poll() is None:
                waiting.kill()
                waiting.wait()
    assert not lane_lock.exists() and not store_lock.exists()
    (released_lock / owner.name).unlink()
    released_lock.rmdir()

    store_lock.mkdir()
    stale_owner.touch()
    assert call("snapshot", side)["commitId"]
    assert not store_lock.exists()

    if sys.platform == "linux":
        store_lock.mkdir()
        (store_lock / f"{host}-{os.getpid()}-s0-reused").touch()
        assert call("snapshot", side)["commitId"]
        assert not store_lock.exists()

    legacy = side / ".jj/workspace-config.toml"
    legacy.write_text('[ui]\ncolor = "never"\n')
    blocked = call("snapshot", side, code=1)
    assert blocked["code"] == "unknown" and "unmigrated repository configuration" in blocked["message"]
    legacy.unlink()
    assert not lane_lock.exists() and not store_lock.exists()

    unsupported = scratch / "unsupported"
    unsupported.write_text("#!/bin/sh\nprintf '%s\\n' 'jj 0.38.9'\n")
    unsupported.chmod(0o700)
    assert call("root", repo, code=1, executable=unsupported)["code"] == "unsupported_version"
    assert call("root", repo, code=1, executable=scratch / "absent")["code"] == "not_installed"
    (repo / "untracked.txt").write_text("new file contents\n")
    new_snapshot = call("snapshot", repo)
    assert run_jj(repo, "--ignore-working-copy", "file", "show", "-r", new_snapshot["commitId"], "untracked.txt") == "new file contents\n"
    refusal = scratch / "snapshot-refusal"
    refusal.write_text("""#!/bin/sh
for arg do
    if [ "$arg" = "--version" ]; then printf 'jj 0.39.0\\n'; exit 0; fi
done
printf 'Warning: Refused to snapshot some files:\\n' >&2
""")
    refusal.chmod(0o700)
    assert call("snapshot", repo, code=1, executable=refusal)["code"] == "snapshot_refused"
    assert not store_lock.exists() and not (repo / ".jj/smithers.lock").exists()

print("Jujutsu capture pinned the commit and change to the operation, restored bytes, and honored shared workspace locks.")
