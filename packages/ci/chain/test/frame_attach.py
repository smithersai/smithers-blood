"""Local P41 companion probe for the installed, trusted smithers-ci binary.

    python3 packages/ci/chain/test/frame_attach.py /absolute/path/to/smithers-ci

Each start measures wall time from launching attach in a fresh store through
reading the first sync.progress from watch --after 0 --once. The CLI performs
the entire attach synchronously. This interval includes all three commits,
two process starts, the event query and JSON decoding. It is a conservative
CLI measurement, distinct from the upstream in-process asynchronous client.
The Git fixture is generated privately. No build, verification or script runs.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


STARTS = 30
LIMIT_NS = 2_000_000_000


def command(args, repo, env):
    result = subprocess.run(args, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, check=True, timeout=30)
    if result.stderr:
        raise RuntimeError(f"unexpected stderr from {args[1]}")
    return result.stdout


def exercise(exe, root):
    repo = root / "press"
    repo.mkdir(mode=0o700)
    env = {
        "HOME": str(root), "TMPDIR": str(root), "LC_ALL": "C", "PATH": os.defpath,
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file",
        "GIT_AUTHOR_DATE": "2026-12-30T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-30T00:00:00Z",
    }

    def git(*args):
        return command(["git", "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgsign=false",
                        "-c", "user.name=Fixture", "-c", "user.email=ci@example.invalid", *args],
                       repo, env).decode().strip()

    def cli(*args):
        return json.loads(command([str(exe), *args, "--json"], repo, env))

    git("init", "-q", "-b", "main", "--template=")
    files = {"package.json": '{"scripts":{"test":"node -e 0"}}',
             "src/m1.js": "export const m1 = 1\n", "src/m2.js": "export const m2 = 2\n"}
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(body)
        git("add", "--", name)
        git("commit", "-qm", name)
    tip = git("rev-parse", "HEAD")
    times = []
    for i in range(STARTS):
        store = root / f"state-{i}"
        if store.exists():
            raise ValueError("store must be new")
        env["SMITHERS_CI_STATE_DIR"] = str(store)
        start = time.perf_counter_ns()
        op = cli("attach", "--key", f"attach-{i}", "--rev", "0")
        page = cli("watch", "--after", "0", "--once")
        first = next(event["data"] for event in page["items"] if event["type"] == "sync.progress")
        times.append(time.perf_counter_ns() - start)

        if op["state"] != "done" or op["oid"] != tip or page["more"]:
            raise ValueError(f"attach {i} did not finish or returned a partial event page")
        progress = [event["data"] for event in page["items"] if event["type"] == "sync.progress"]
        if first != {"done": 1, "total": 3, "gap": 2} or progress != [
                {"done": n, "total": 3, "gap": 3 - n} for n in (1, 2, 3)]:
            raise ValueError(f"invalid sync progress on start {i}")
        status = cli("status")
        if status["unsafeHead"] != tip or status["safeHead"] is not None or status["sync"]["done"] != 3:
            raise ValueError(f"unexpected managed status on start {i}")
        if not (store / "l2.sqlite").is_file() or list(store.glob("git-*")):
            raise ValueError(f"missing private database or stale Git copy on start {i}")
    if git("rev-parse", "HEAD") != tip or git("status", "--porcelain"):
        raise ValueError("inspection mutated the fixture")
    return times


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="absolute path to a trusted installed smithers-ci")
    args = parser.parse_args()
    if not args.binary.is_absolute():
        parser.error("supply the absolute path to a trusted executable")
    exe = args.binary.resolve(strict=True)
    if not exe.is_file() or not os.access(exe, os.X_OK):
        parser.error("expected a regular executable file")
    print(f"smithers-ci SHA-256 {hashlib.sha256(exe.read_bytes()).hexdigest()}", flush=True)
    with tempfile.TemporaryDirectory(prefix="p41-attach-") as tmp:
        times = exercise(exe, Path(tmp).resolve())
    if len(times) != STARTS or min(times) <= 0:
        raise ValueError("need 30 positive samples")
    print(json.dumps({"first_progress_ns": times}, separators=(",", ":")))
    ordered = sorted(times)
    p50, p95 = ordered[14], ordered[28]  # P41 uses nearest rank.
    print(f"CLI attach through watch n=30 p50={p50/1e6:.6f} ms p95={p95/1e6:.6f} ms "
          f"max={ordered[-1]/1e6:.6f} ms p95 <= 2000 ms {'met' if p95 <= LIMIT_NS else 'missed'}")
    if p95 > LIMIT_NS:
        raise SystemExit("CLI attach latency threshold missed")


if __name__ == "__main__":
    main()
