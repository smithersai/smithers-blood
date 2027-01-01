#!/usr/bin/env python3
"""Exercise an installed smithers-ci with a local Git line and independent processes."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import time


def check(binary, root):
    repo, state = root / "repo", root / "state"
    repo.mkdir(mode=0o700)
    state.mkdir(mode=0o700)
    env = {
        "HOME": str(root), "PATH": os.defpath, "TMPDIR": str(root),
        "SMITHERS_CI_STATE_DIR": str(state),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
    }

    def git(*args):
        result = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, *args],
                                cwd=repo, env=env, capture_output=True, timeout=15, check=True)
        return result.stdout.decode().strip()

    def commit(value):
        (repo / "sample.txt").write_text(value + "\n")
        git("add", "sample.txt")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-qm", value)
        return git("rev-parse", "HEAD")

    def spawn(*args):
        return subprocess.Popen([str(binary), *args, "--json"], cwd=repo, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def finish(process):
        try:
            out, err = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        assert out and not err, (process.args, process.returncode, out, err)
        return process.returncode, json.loads(out)

    def cli(*args, expected=0):
        code, body = finish(spawn(*args))
        assert code == expected, (args, code, body)
        return body

    git("init", "-q", "-b", "main")
    initial = commit("first")
    attach = ("attach", "--history", "1", "--rev", "0", "--key", "initial")
    accepted = cli(*attach)
    assert accepted["state"] == "done" and accepted["oid"] == initial
    assert cli(*attach) == accepted
    settings = cli("settings")
    rev = settings["rev"]
    start = accepted["seq"]
    stream = spawn("watch", "--after", str(start - 1))
    events, carry = [], bytearray()
    selector = selectors.DefaultSelector()
    selector.register(stream.stdout, selectors.EVENT_READ)

    def receive_through(seq):
        deadline = time.monotonic() + 15
        while not events or events[-1]["seq"] < seq:
            timeout = deadline - time.monotonic()
            assert timeout > 0 and selector.select(timeout), ("watch timeout", seq, events)
            chunk = os.read(stream.stdout.fileno(), 65536)
            assert chunk, ("watch closed", stream.poll(), events)
            carry.extend(chunk)
            while b"\n" in carry:
                line, _, tail = carry.partition(b"\n")
                carry[:] = tail
                entry = json.loads(line)
                assert entry["seq"] == start + len(events), (entry, events)
                events.append(entry)

    try:
        # Block on a real event to ensure the streaming reader is live before any new write.
        receive_through(start)
        assert events[0]["data"] == accepted
        writers = [("settings", "set", "--cold-hours", hours, "--rev", str(rev), "--key", "race-" + hours)
                   for hours in ("12", "18")]
        processes = [spawn(*command) for command in writers]
        replies = [finish(process) for process in processes]
        assert sorted(code for code, _ in replies) == [0, 4], replies
        winner = next(i for i, (code, _) in enumerate(replies) if code == 0)
        chosen = writers[winner]
        operation, rejected = replies[winner][1], replies[1 - winner][1]
        assert operation["state"] == "done" and operation["rev"] == rev + 1
        assert rejected["code"] == "stale" and rejected["currentRev"] == rev + 1
        receive_through(operation["seq"])
        assert [item["type"] for item in events[1:]] == ["settings.changed", "operation.changed"]
        assert events[-1]["data"] == operation
        saved = cli("settings")
        assert saved["coldHours"] == int(chosen[3]) and saved["rev"] == rev + 1
        assert cli(*chosen) == cli("op", "--key", chosen[-1]) == operation
        altered = (*chosen[:3], "17", *chosen[4:])
        assert cli(*altered, expected=1)["code"] == "conflict"
        assert cli("watch", "--after", str(operation["seq"]), "--once")["items"] == []
        tip = commit("second")
        sync = ("sync", "--key", "advance", "--rev", str(rev + 1))
        advanced = cli(*sync)
        assert advanced["state"] == "done" and advanced["oid"] == tip, advanced
        receive_through(advanced["seq"])
        assert [e["data"]["oid"] for e in events if e["type"] == "head.unsafe"] == [tip]
        assert cli(*sync) == advanced and cli(*chosen) == operation and cli(*attach) == accepted
        status = cli("status")
        assert status["seq"] == advanced["seq"] and status["rev"] == rev + 1
        assert status["unsafeHead"] == tip and status["safeHead"] is None
        duplicate = ("settings", "set", "--cold-hours", "14", "--rev", str(rev + 1), "--key", "repeat")
        copies = [spawn(*duplicate), spawn(*duplicate)]
        remembered = [finish(process) for process in copies]
        assert remembered[0] == remembered[1] and remembered[0][0] == 0, remembered
        last = remembered[0][1]
        assert last["seq"] == advanced["seq"] + 2 and last["rev"] == rev + 2
        receive_through(last["seq"])
        assert cli(*duplicate) == last and cli(*sync) == advanced
        assert cli("settings")["rev"] == rev + 2
        page = cli("watch", "--after", str(start - 1), "--once")
        assert page["items"] == events and not page["more"] and page["next"] == last["seq"]
        assert git("rev-parse", "HEAD") == tip and not git("status", "--porcelain")
        print(f"PASS watch {start}..{last['seq']} ({len(events)} contiguous events), "
              f"{chosen[-1]} won, simultaneous replays agreed, stale={rejected['currentRev']}, replays and conflict, second head, clean Git")
    finally:
        selector.close()
        if stream.poll() is None:
            stream.terminate()
        try:
            stream.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            stream.kill()
            stream.communicate()


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="watch-race-") as temp:
        check(executable, Path(temp))
