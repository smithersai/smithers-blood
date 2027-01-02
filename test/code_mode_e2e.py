"""Drive the host CLI with a recorded container transport, without executing guest source."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import sqlite3
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


binary = Path(sys.argv[1]).resolve()
image = "sha256:" + "3" * 64
socket = "/var/run/docker.sock"

with tempfile.TemporaryDirectory(prefix="blood-code-mode-") as scratch:
    root = Path(scratch).resolve()
    driver = root / "docker"
    driver.write_text(f"#!{sys.executable}\n" + r'''
import fcntl
import json
import os
from pathlib import Path
import select
import signal
import sys
import time

root = Path(__file__).parent
with (root / "calls").open("a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\n")
args = sys.argv[2:]
if args[0] == "info":
    if (root / "engine-error").exists():
        sys.exit(125)
    print("ready" if not (root / "unsupported").exists() else "unsupported")
elif args[:2] == ["image", "inspect"]:
    if (root / "image-error").exists():
        sys.exit(125)
    print("ready")
elif args[:2] == ["container", "rm"]:
    failures = root / "cleanup-failures"
    if failures.exists() and (remaining := int(failures.read_text())) > 0:
        failures.write_text(str(remaining - 1))
        sys.exit(125)
    live = root / args[-1]
    if live.exists():
        os.kill(int(live.read_text()), signal.SIGTERM)
        live.unlink()
    print(args[-1])
elif args[0] == "run":
    assert "BLOOD_CODE_MODE_HOST_FIXTURE" not in os.environ
    if args[-2] in ("--tools", "--system-tools", "--validate"):
        source = sys.stdin.buffer.read(int(args[-1]))
        assert len(source) == int(args[-1])

        def send(line):
            os.write(1, line + b"\n")

        def request(flow, value):
            frame = b"@smithers.call " + json.dumps({"flow": flow, "input": value}).encode()
            os.write(1, frame[:20])
            time.sleep(0.002)
            send(frame[20:])
            return json.loads(sys.stdin.buffer.readline())

        if args[-2] == "--validate":
            if source in (b"validate-invalid", b"agent-bad-syntax"):
                send(b"@smithers.code/1 compile_failed")
                send(b"fixture compiler rejected the cell")
                sys.exit(40)
            if source == b"validate-bad-exit":
                send(b"@smithers.code/1 validated")
                sys.exit(40)
            if source == b"validate-ready":
                send(b"@smithers.code/1 ready")
                send(b'@smithers.call {"flow":"echo","input":1}')
                assert not select.select([sys.stdin], [], [], 0.1)[0]
            elif source == b"validate-extra-output":
                send(b"@smithers.code/1 validated")
                send(b"unexpected program output")
            else:
                assert source in (b"validate-good", b"agent-frame", b"agent-continue", b"agent-park")
                send(b"@smithers.code/1 validated")
        elif source == b"tools-no-header":
            send(b"not a trusted start")
            send(b"@smithers.code/1 ready")
            send(b'@smithers.call {"flow":"echo","input":1}')
            assert not select.select([sys.stdin], [], [], 0.1)[0]
        elif source == b"tools-compile-failure":
            send(b"@smithers.code/1 compile_failed")
            send(b'@smithers.call {"flow":"echo","input":1}')
            assert not select.select([sys.stdin], [], [], 0.1)[0]
            sys.exit(40)
        else:
            os.write(1, b"@smithers.")
            time.sleep(0.02)
            send(b"code/1 ready")
            if source == b"tools-roundtrip":
                assert request("echo", {"z": 3, "a": None}) == {"ordinal": 0, "ok": True, "value": {"a": None, "z": 3}}
                denied = request("filesystem/read", "/")
                assert denied["ordinal"] == 1 and not denied["ok"] and denied["error"]["code"] == "tool_unavailable"
                missing = request("count-lines", {})
                assert missing["ordinal"] == 2 and not missing["ok"] and missing["error"]["code"] == "invalid_input"
                assert request("count-lines", "first\nsecond") == {"ordinal": 3, "ok": True, "value": 2}
                os.write(1, b"returned only guest logs")
            elif source in (b"run-status-tools", b"run-status-missing", b"run-status-policy-swap"):
                assert args[-2] == "--system-tools"
                assert request("echo", "before ledger status")["value"] == "before ledger status"
                if source == b"run-status-policy-swap":
                    (root / "policy-is-bound").touch()
                    deadline = time.monotonic() + 6
                    while not (root / "policy-swap-done").exists():
                        assert time.monotonic() < deadline
                        time.sleep(0.01)
                run_id = "not-a-run" if source == b"run-status-missing" else "fixture-run"
                row = request("runs/status", {"runId": run_id})
                send(json.dumps(row).encode())
            elif source == b"system-tools":
                assert args[-2] == "--system-tools"
                clock = request("sys/now", None)
                randomness = request("sys/random", None)
                assert clock["ok"] and clock["ordinal"] == 0
                assert randomness["ok"] and randomness["ordinal"] == 1
                assert type(clock["value"]) is int and 0 <= randomness["value"] < 1
                send(json.dumps([clock["value"], randomness["value"]]).encode())
            elif source == b"agent-frame":
                assert args[-2] == "--system-tools"
                assert request("echo", "before") == {"ordinal": 0, "ok": True, "value": "before"}
                assert request("sys/now", None)["error"]["code"] == "tool_unavailable"
                proposal = {"_tag": "complete", "output": "finished", "value": None}
                assert request("cell/transition", proposal) == {"ordinal": 2, "ok": True, "value": proposal}
                assert request("echo", "late")["error"]["code"] == "run_completed"
                assert request("cell/transition", {"_tag": "park", "reason": "waiting-event", "message": "late"})[
                    "error"]["code"] == "run_completed"
                if (root / "agent-exit").exists():
                    sys.exit(41)
                send(b"frame logs")
            elif source == b"agent-park":
                assert request("cell/transition", {"_tag": "continue"})["error"]["code"] == "invalid_transition"
                proposal = {"_tag": "park", "reason": "waiting-event", "message": "waiting for fixture"}
                assert request("cell/transition", proposal) == {"ordinal": 1, "ok": True, "value": proposal}
            elif source == b"agent-continue":
                send(b"continue logs")
            elif source == b"agent-escaped-output":
                for _ in range(15):
                    send(b"\x00" * 4095)
                send(b"\x00" * 4063)
            elif source in (b"tools-durable", b"tools-durable-changed", b"tools-race"):
                if (root / "tool-hot-wait").exists():
                    (root / "tool-hot-ready").touch()
                    deadline = time.monotonic() + 8
                    while not (root / "tool-hot-resume").exists():
                        assert time.monotonic() < deadline
                        time.sleep(0.01)
                tag = "changed" if (root / "tool-variant").exists() else "initial"
                if source == b"tools-race":
                    counter = root / "tool-race-counter"
                    with counter.open("a+") as slots:
                        fcntl.flock(slots, fcntl.LOCK_EX)
                        slots.seek(0)
                        tag = f"contender-{len(slots.read().splitlines())}"
                        slots.write(tag + "\n")
                    deadline = time.monotonic() + 5
                    while len(counter.read_text().splitlines()) < 2:
                        assert time.monotonic() < deadline
                        time.sleep(0.01)
                assert request("echo", tag) == {"ordinal": 0, "ok": True, "value": tag}
                if (root / "tool-pause").exists():
                    name = next(arg[7:] for arg in args if arg.startswith("--name="))
                    (root / name).write_text(str(os.getpid()))
                    time.sleep(60)
                if (root / "tool-resource-stop").exists():
                    sys.exit(137)
                if not (root / "tool-short").exists():
                    assert request("count-lines", "first\nsecond") == {"ordinal": 1, "ok": True, "value": 2}
                if (root / "tool-null").exists():
                    assert request("echo", None) == {"ordinal": 2, "ok": True, "value": None}
                if (root / "tool-long").exists():
                    request("echo", None)
                send(b"persistent replies")
            elif source == b"tools-budget":
                for ordinal in range(16):
                    assert request("echo", None) == {"ordinal": ordinal, "ok": True, "value": None}
                send(b'@smithers.call {"flow":"echo","input":null}')
                time.sleep(2)
            elif source == b"tools-overflow":
                send(b"@smithers.call " + b"x" * 8192)
            elif source == b"tools-nonutf8":
                send(b'@smithers.call {"flow":"echo","input":"\xff"}')
            elif source == b"tools-unpaired":
                send(b'@smithers.call {"flow":"echo","input":"\\ud800"}')
            elif source == b"tools-missing":
                send(b'@smithers.call {"flow":"echo"}')
            elif source == b"tools-ordinal":
                send(b'@smithers.call {"flow":"echo","input":1,"ordinal":0}')
            elif source == b"tools-unterminated":
                os.write(1, b'@smithers.call {"flow":"echo","input":1}')
            else:
                assert False, source
        sys.exit(0)
    source = sys.stdin.buffer.read()
    size = {b"exact": 65536, b"overflow": 65537}.get(source)
    if size is not None:
        sys.stdout.buffer.write(b"X" * size)
    elif source == b"bad":
        print("fixture diagnostic")
        sys.exit(40)
    elif source == b"fail":
        sys.exit(41)
    elif source == b"unavailable":
        sys.exit(125)
    elif source == b"signal":
        os.kill(os.getpid(), signal.SIGKILL)
    elif source == b"hold":
        name = next(arg[7:] for arg in args if arg.startswith("--name="))
        (root / name).write_text(str(os.getpid()))
        time.sleep(60)
    else:
        sys.stdout.buffer.write(source)
else:
    sys.exit(125)
''')
    driver.chmod(0o700)

    def call(source, endpoint=socket, image_id=image, tools=False):
        arguments = [binary, "code-mode", driver, endpoint, image_id]
        if tools:
            arguments.append("--tools")
        return subprocess.run(arguments, input=source,
                              capture_output=True, timeout=12, check=False,
                              env=dict(os.environ, BLOOD_CODE_MODE_HOST_FIXTURE="example"))

    for code in (b"", b"hello\0there", b"x" * 65537, b"\xff"):
        result = call(code)
        assert result.returncode == 1 and json.loads(result.stderr) == {"error": "unsupported"}, result
    for endpoint, image_id in (("tcp://example.invalid", image), (socket, "ubuntu:latest")):
        result = call(b"valid", endpoint, image_id)
        assert result.returncode == 1 and json.loads(result.stderr) == {"error": "unsupported"}, result
    assert not (root / "calls").exists()

    (root / "unsupported").touch()
    result = call(b"valid")
    assert result.returncode == 1 and json.loads(result.stderr) == {"error": "unsupported"}, result
    (root / "unsupported").unlink()
    stopped = [json.loads(line) for line in (root / "calls").read_text().splitlines()]
    assert len(stopped) == 1 and stopped[0][1] == "info", stopped

    for stage in ("engine", "image"):
        marker = root / f"{stage}-error"
        marker.touch()
        result = call(b"valid")
        assert result.returncode == 1 and json.loads(result.stderr) == {"error": "unavailable", "stage": stage}, result
        marker.unlink()

    for source, status, output in (
        (b"hello", "completed", "hello"),
        (b"exact", "completed", "X" * 65536),
        (b"overflow", "output_limit", ""),
        (b"bad", "compile_failed", "fixture diagnostic\n"),
        (b"fail", "program_failed", ""),
        (b"signal", "terminated", ""),
    ):
        result = call(source)
        assert result.returncode == 0 and result.stderr == b"", result
        assert json.loads(result.stdout) == {"status": status, "output": output}

    result = call(b"unavailable")
    assert result.returncode == 1 and json.loads(result.stderr) == {"error": "unavailable", "stage": "launch"}, result

    calls = [json.loads(line) for line in (root / "calls").read_text().splitlines()]
    assert all(args[0] == "--host=unix://" + socket for args in calls)
    launches = [args for args in calls if args[1] == "run"]
    assert len(launches) == 7
    names = []
    for args in launches:
        name = next(arg.removeprefix("--name=") for arg in args if arg.startswith("--name="))
        assert re.fullmatch(r"smithers-code-[\da-f]{64}", name), name
        assert args[1:] == [
            "run", "--rm", "--init", "--interactive", "--pull=never", "--runtime=runsc", "--network=none",
            "--ipc=none", "--cgroupns=private", "--read-only", "--no-healthcheck", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user=65532:65532", "--cpus=1", "--memory=536870912",
            "--memory-swap=536870912", "--pids-limit=48", "--log-driver=none", "--label=org.smithers.code-mode=true",
            "--tmpfs=/work:rw,exec,nosuid,nodev,size=100663296,uid=65532,gid=65532,mode=0700",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=33554432,uid=65532,gid=65532,mode=0700", "--workdir=/work",
            "--env=HOME=/work", "--env=TMPDIR=/tmp", "--entrypoint=/usr/bin/timeout", f"--name={name}", image,
            "--signal=KILL", "20s", "/bin/sh", "/opt/smithers-code/run",
        ], args
        names.append(name)
    removals = [args for args in calls if args[1:3] == ["container", "rm"]]
    assert len(set(names)) == len(names) and [args[-1] for args in removals] == names

    # Acknowledge verified cleanup with exactly one byte and EOF. A missing
    # or malformed acknowledgment leaves the watchdog responsible for removal.
    name = "smithers-code-" + "4" * 64
    watch = [binary, "code-mode-watch", driver, socket, image, name]
    for message in (b"", b"?", b"D!", b"D"):
        before = (root / "calls").read_bytes()
        result = subprocess.run(watch, input=message, capture_output=True, timeout=14)
        assert result.returncode == 0 and result.stdout == b"ready\n" and not result.stderr, result
        delta = (root / "calls").read_bytes()[len(before):]
        expected = [] if message == b"D" else [["--host=unix://" + socket, "container", "rm", "-f", name]]
        assert [json.loads(line) for line in delta.splitlines()] == expected, (message, delta)

    # Exhaust the host's three attempts. A reply must await the watchdog,
    # including when it too exhausts its cleanup budget.
    failures = root / "cleanup-failures"
    for failed, removals in ((3, 4), (6, 6)):
        failures.write_text(str(failed))
        before = (root / "calls").read_bytes()
        result = call(b"hello")
        if failed == 3:
            assert result.returncode == 0 and not result.stderr, result
            assert json.loads(result.stdout) == {"status": "completed", "output": "hello"}
        else:
            assert result.returncode == 1 and not result.stdout, result
            assert json.loads(result.stderr) == {"error": "runtime_failed", "stage": "cleanup"}, result
        assert failures.read_text() == "0"
        failures.unlink()
        calls = [json.loads(line) for line in (root / "calls").read_bytes()[len(before):].splitlines()]
        launch, = [args for args in calls if args[1] == "run"]
        name = next(arg.removeprefix("--name=") for arg in launch if arg.startswith("--name="))
        removed = [args[-1] for args in calls if args[1:3] == ["container", "rm"]]
        assert removed == [name] * removals, removed

    # When the client dies, the independent watchdog reads EOF and removes the guest.
    host_process = subprocess.Popen([binary, "code-mode", driver, socket, image], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        host_process.stdin.write(b"hold")
        host_process.stdin.close()
        deadline = time.monotonic() + 5
        while not (live := list(root.glob("smithers-code-*"))):
            assert time.monotonic() < deadline and host_process.poll() is None
            time.sleep(0.02)
        assert len(live) == 1
        host_process.kill()
        host_process.wait(5)
        deadline = time.monotonic() + 8
        while live[0].exists():
            assert time.monotonic() < deadline, "watchdog did not clean up after the client's death"
            time.sleep(0.02)
    finally:
        if host_process.poll() is None:
            host_process.kill()
            host_process.wait(5)
        host_process.stdout.close()
        host_process.stderr.close()


    def tool_status(source, status, output=None):
        result = call(source, tools=True)
        assert result.returncode == 0 and result.stderr == b"", result
        answer = json.loads(result.stdout)
        assert answer["status"] == status, answer
        if output is not None:
            assert answer["output"] == output, answer
        return answer

    tool_status(b"tools-roundtrip", "completed", "returned only guest logs")
    tool_status(b"tools-budget", "call_limit", "")
    tool_status(b"tools-compile-failure", "compile_failed", '@smithers.call {"flow":"echo","input":1}\n')

    for source, expected in [
        (b"validate-good", {"status": "validated", "output": ""}),
        (b"validate-invalid", {"status": "compile_failed", "output": "fixture compiler rejected the cell\n"}),
        (b"validate-ready", {"status": "protocol_failed", "output": ""}),
        (b"validate-extra-output", {"status": "protocol_failed", "output": ""}),
        (b"validate-bad-exit", {"status": "protocol_failed", "output": ""}),
    ]:
        result = subprocess.run([binary, "code-mode", driver, socket, image, "--validate"], input=source,
                                capture_output=True, timeout=15)
        assert result.returncode == 0 and not result.stderr and json.loads(result.stdout) == expected, result
    tool_status(b"tools-no-header", "protocol_failed")
    for scenario in (b"tools-overflow", b"tools-nonutf8", b"tools-unpaired", b"tools-missing",
                     b"tools-ordinal", b"tools-unterminated"):
        tool_status(scenario, "protocol_failed", "")


    ledger = root / "calls.sqlite"

    def durable_args(file=ledger, chain="demo", link=0):
        return [binary, "code-mode", driver, socket, image, "--tools",
                "--journal", file, "--chain", chain, "--link", str(link)]

    def durable(source=b"tools-durable", error=None, file=ledger, chain="demo", link=0):
        result = subprocess.run(durable_args(file, chain, link), input=source, capture_output=True, timeout=14)
        if error is not None:
            assert result.returncode == 1 and not result.stdout, result
            assert json.loads(result.stderr)["error"] == error, result
            return json.loads(result.stderr)
        assert result.returncode == 0 and not result.stderr, result
        return json.loads(result.stdout)

    def journal_rows(chain="demo", link=0, file=ledger):
        with sqlite3.connect(file) as reader:
            records = reader.execute(
                "SELECT ordinal, reply FROM code_calls WHERE chain = ? AND link = ? ORDER BY ordinal", (chain, link)
            ).fetchall()
            stamp = reader.execute("SELECT completed FROM code_links WHERE chain = ? AND link = ?", (chain, link)).fetchone()
        return [(ordinal, json.loads(reply)) for ordinal, reply in records], stamp

    system = [binary, "code-mode", driver, socket, image, "--system-tools"]
    no_journal = subprocess.run(system, input=b"system-tools", capture_output=True, timeout=12)
    assert no_journal.returncode == 2 and not no_journal.stdout, no_journal
    system += ["--journal", ledger, "--chain", "journaled-system", "--link", "0"]
    started = time.time_ns() // 1_000_000
    first = subprocess.run(system, input=b"system-tools", capture_output=True, timeout=12)
    assert first.returncode == 0 and not first.stderr, first
    output = json.loads(first.stdout)
    clock, randomness = json.loads(output["output"])
    assert output["status"] == "completed" and started <= clock <= time.time_ns() // 1_000_000
    assert 0 <= randomness < 1
    system_rows = ([
        (0, {"ordinal": 0, "ok": True, "value": clock}),
        (1, {"ordinal": 1, "ok": True, "value": randomness}),
    ], (2,))
    assert journal_rows("journaled-system") == system_rows
    time.sleep(0.02)
    replay = subprocess.run(system, input=b"system-tools", capture_output=True, timeout=12)
    assert replay.returncode == 0 and replay.stdout == first.stdout and not replay.stderr, replay
    assert journal_rows("journaled-system") == system_rows
    durable(b"system-tools", error="replay_divergence", chain="journaled-system")

    concurrent_system = system.copy()
    concurrent_system[9] = "racing-system"
    with ThreadPoolExecutor(max_workers=4) as pool:
        contenders = list(pool.map(lambda _: subprocess.run(
            concurrent_system, input=b"system-tools", capture_output=True, timeout=12), range(4)))
    assert all(result.returncode == 0 and not result.stderr for result in contenders), contenders
    assert all(result.stdout == contenders[0].stdout for result in contenders)
    race_clock, race_random = json.loads(json.loads(contenders[0].stdout)["output"])
    assert journal_rows("racing-system") == ([
        (0, {"ordinal": 0, "ok": True, "value": race_clock}),
        (1, {"ordinal": 1, "ok": True, "value": race_random}),
    ], (2,))

    fixtures = Path(__file__).with_name("fixtures")
    observer_state = root / "observer state:fixture.sqlite"
    observer_policy = root / "policy.json"
    with sqlite3.connect(observer_state) as db:
        db.executescript((fixtures / "run_store_v1001.sql").read_text())
        db.executescript((fixtures / "run_store_v1003.sql").read_text())
        db.execute("""INSERT INTO flows_runs (run_id, status, created_at_ms, state_json)
            VALUES ('fixture-run', 'pending', 0, '{"secretFixture":"must stay outside tool results"}')""")
    observer_policy.write_text('{"rules":[]}')
    observer = [binary, "code-mode", driver, socket, image, "--run-status-tools", "--journal", ledger,
                "--chain", "observer", "--link", "0", "--state", observer_state, "--policy", observer_policy]

    def observe(options=observer, source=b"run-status-tools", error=None):
        result = subprocess.run(options, input=source, capture_output=True, timeout=16)
        if error:
            assert result.returncode == 1 and not result.stdout, result
            assert json.loads(result.stderr)["error"] == error, result
            return None
        assert result.returncode == 0 and not result.stderr, result
        assert b"secretFixture" not in result.stdout, result
        return json.loads(result.stdout)

    assert observe() == {"status": "approval_required", "output": ""}
    first_row = (0, {"ordinal": 0, "ok": True, "value": "before ledger status"})
    assert journal_rows("observer") == ([first_row], (None,))
    with sqlite3.connect(ledger) as read:
        assert read.execute("SELECT count(*) FROM sqlite_schema WHERE name = 'code_call_policies'").fetchone() == (0,)
    allow_rules = [{"effect": "allow", "pattern": {"action": "fs:read", "resource": str(observer_state)}}]
    observer_policy.write_text(json.dumps({"rules": allow_rules}))
    allow_digest = hashlib.sha256(b"authorize-policy-v1:" + json.dumps(allow_rules, separators=(",", ":")).encode()).hexdigest()
    allowed = observe()
    pending = {"ordinal": 1, "ok": True, "value": {"runId": "fixture-run", "status": "pending"}}
    assert allowed["status"] == "completed" and json.loads(allowed["output"]) == pending
    assert journal_rows("observer") == ([first_row, (1, pending)], (2,))
    with sqlite3.connect(ledger) as read:
        assert read.execute("SELECT ordinal,policy_digest FROM code_call_policies WHERE chain='observer' AND link=0").fetchall() == [
            (1, allow_digest),
        ]
    with sqlite3.connect(observer_state) as db:
        db.execute("UPDATE flows_runs SET status = 'completed' WHERE run_id = 'fixture-run'")
    assert observe() == allowed
    fresh = observer.copy()
    fresh[11] = "1"
    assert json.loads(observe(fresh)["output"])["value"]["status"] == "completed"
    fresh[11] = "2"
    missing = json.loads(observe(fresh, b"run-status-missing")["output"])
    assert not missing["ok"] and missing["error"]["code"] == "run_not_found"
    deny_rules = [{"effect": "deny", "pattern": {"action": "fs:read", "resource": str(observer_state)}}]
    observer_policy.write_text(json.dumps({"rules": deny_rules}))
    deny_digest = hashlib.sha256(b"authorize-policy-v1:" + json.dumps(deny_rules, separators=(",", ":")).encode()).hexdigest()
    fresh[11] = "3"
    denied = json.loads(observe(fresh)["output"])
    assert not denied["ok"] and denied["error"]["code"] == "permission_denied"
    assert observe() == allowed
    with sqlite3.connect(ledger) as read:
        assert read.execute("""SELECT link,policy_digest FROM code_call_policies
            WHERE chain='observer' AND link IN (0,3) ORDER BY link""").fetchall() == [(0, allow_digest), (3, deny_digest)]


    fresh[11] = "4"
    with subprocess.Popen(fresh, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as swapping:
        swapping.stdin.write(b"run-status-policy-swap")
        swapping.stdin.close()
        swapping.stdin = None
        deadline = time.monotonic() + 8
        while not (root / "policy-is-bound").exists():
            assert time.monotonic() < deadline and swapping.poll() is None
            time.sleep(0.02)
        observer_policy.write_text(json.dumps({
            "rules": [{"effect": "allow", "pattern": {"action": "fs:read", "resource": str(observer_state)}}],
        }))
        (root / "policy-swap-done").touch()
        stdout, stderr = swapping.communicate(timeout=12)
        assert swapping.returncode == 0 and not stderr, swapping
        assert json.loads(json.loads(stdout)["output"])["error"]["code"] == "permission_denied"
    fresh[11] = "5"
    assert json.loads(observe(fresh)["output"])["value"]["status"] == "completed"

    fresh[11] = "6"
    with sqlite3.connect(ledger) as write:
        write.executescript("""CREATE TRIGGER fail_policy_audit BEFORE INSERT ON code_call_policies
            WHEN NEW.chain='observer' AND NEW.link=6 BEGIN SELECT RAISE(ABORT, 'refuse audit'); END;""")
    observe(fresh, error="tool_journal_unavailable")
    assert journal_rows("observer", 6) == ([first_row], (None,))
    with sqlite3.connect(ledger) as write:
        assert write.execute("SELECT count(*) FROM code_call_policies WHERE chain='observer' AND link=6").fetchone() == (0,)
        write.execute("DROP TRIGGER fail_policy_audit")
    assert json.loads(observe(fresh)["output"])["value"]["status"] == "completed"
    with sqlite3.connect(ledger) as read:
        assert read.execute("SELECT policy_digest FROM code_call_policies WHERE chain='observer' AND link=6").fetchone() == (allow_digest,)

    observer_policy.chmod(0o622)
    observe(error="invalid_tool_policy")
    observer_policy.chmod(0o600)
    observer_policy.write_text('{"rules":[{"effect":"allow","pattern":{"action":"invalid:*","resource":"**"}}]}')
    observe(error="invalid_tool_policy")
    confused = observer.copy()
    confused[13] = ledger
    observe(confused, error="invalid_tool_state")

    alias = root / "state-hard-link.sqlite"
    os.link(observer_state, alias)
    confused = observer.copy()
    confused[7] = alias
    observe(confused, error="invalid_tool_state")
    alias.unlink()
    observer_policy.write_text(json.dumps({"rules": allow_rules}))
    alias_policy = root / "alias-policy.json"
    alias_policy.symlink_to(observer_policy)
    confused = observer.copy()
    confused[15] = alias_policy
    observe(confused, error="invalid_tool_policy")
    fresh[11] = "8"
    redirected = root / "replacement.sqlite"
    with sqlite3.connect(observer_state) as old, sqlite3.connect(redirected) as copied:
        old.backup(copied)
    os.replace(redirected, observer_state)
    observe(error="replay_divergence")
    assert json.loads(observe(fresh)["output"])["value"]["status"] == "completed"

    (root / "tool-pause").touch()
    proc = subprocess.Popen(durable_args(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        proc.stdin.write(b"tools-durable")
        proc.stdin.close()
        deadline = time.monotonic() + 8
        while not (live := list(root.glob("smithers-code-*"))):
            assert time.monotonic() < deadline and proc.poll() is None
            time.sleep(0.025)
        assert ledger.stat().st_mode & 0o777 == 0o600
        rows, stamp = journal_rows()
        assert rows == [(0, {"ordinal": 0, "ok": True, "value": "initial"})] and stamp == (None,)
        proc.kill()
        proc.wait(5)
        deadline = time.monotonic() + 8
        while live[0].exists():
            assert time.monotonic() < deadline
            time.sleep(0.025)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(5)
        proc.stdout.close()
        proc.stderr.close()
    (root / "tool-pause").unlink()
    (root / "tool-variant").touch()
    durable(error="replay_divergence")
    assert journal_rows() == (rows, (None,))
    (root / "tool-variant").unlink()

    with sqlite3.connect(ledger) as writer:
        writer.executescript("""
            CREATE TRIGGER abort_reply BEFORE INSERT ON code_calls WHEN NEW.ordinal = 1
            BEGIN SELECT RAISE(ABORT, 'fixture refuses durable reply'); END
        """)
    result = durable(error="tool_journal_unavailable")
    assert result["stage"] == "step" and result["sqliteCode"] & 255 == 19
    assert journal_rows() == (rows, (None,))
    with sqlite3.connect(ledger) as writer:
        writer.execute("DROP TRIGGER abort_reply")
    recovered = durable()
    assert recovered == {"status": "completed", "output": "persistent replies\n"}
    completed = journal_rows()
    assert completed == (rows + [(1, {"ordinal": 1, "ok": True, "value": 2})], (2,))
    assert durable() == recovered and journal_rows() == completed
    durable(b"tools-durable-changed", error="replay_divergence")

    def model_turn(text, stop="stop", *, chain="authored", error=None):
        args = durable_args(chain=chain)
        args[5] = "--model-turn"
        wire = [{"type": "text-delta", "id": "assistant", "text": text}]
        if stop is not None:
            wire.append({"type": "settle", "stopReason": stop})
        result = subprocess.run(args, input=b"\n".join(json.dumps(event).encode() for event in wire),
                                capture_output=True, timeout=14)
        if error:
            assert result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == error, result
        else:
            assert result.returncode == 0 and not result.stderr, result
            return json.loads(result.stdout)

    proposal = "Plan\n```blood\ntools-durable\n```"
    assert model_turn(proposal) == recovered
    assert model_turn(proposal + "\n```Blood\ntools-durable\n```") == recovered
    assert journal_rows("authored") == completed
    before_rejections = (root / "calls").read_bytes()
    model_turn(proposal, "length", chain="unsafe-length", error="output_truncated")
    model_turn(proposal, None, chain="no-settlement", error="model_failed")
    model_turn(proposal + "\n```blood\ntruncated", chain="open-fence", error="output_truncated")
    model_turn("```javascript\ntools-durable\n```", chain="wrong-language", error="no_cell")
    assert (root / "calls").read_bytes() == before_rejections
    model_turn(proposal.replace("tools-durable", "tools-durable-changed"), error="replay_divergence")
    assert journal_rows("authored") == completed

    def agent_frame(source, link):
        args = durable_args(chain="frame", link=link)
        args[5] = "--model-frame"
        events = [{"type": "text-delta", "id": "assistant", "text": f"```blood\n{source}\n```"},
                  {"type": "settle", "stopReason": "stop"}]
        response = subprocess.run(args, input=b"\n".join(json.dumps(event).encode() for event in events),
                                  capture_output=True, timeout=14)
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    (root / "agent-exit").touch()
    assert agent_frame("agent-frame", 0) == {"status": "program_failed", "output": ""}
    partial = journal_rows("frame", 0)
    assert partial[1] == (None,) and len(partial[0]) == 5
    (root / "agent-exit").unlink()
    frame = {"status": "completed", "output": "frame logs\n",
             "transition": {"_tag": "complete", "output": "finished", "value": None}}
    assert agent_frame("agent-frame", 0) == frame
    assert agent_frame("agent-frame", 0) == frame
    assert journal_rows("frame", 0) == (partial[0], (5,))
    assert agent_frame("agent-park", 1) == {"status": "completed", "output": "",
        "transition": {"_tag": "park", "reason": "waiting-event", "message": "waiting for fixture"}}
    assert journal_rows("frame", 1)[1] == (2,)
    assert agent_frame("agent-continue", 2) == {"status": "completed", "output": "continue logs\n",
        "transition": {"_tag": "continue"}}
    assert journal_rows("frame", 2) == ([], (0,))
    durable(b"agent-frame", chain="frame", link=0, error="replay_divergence")

    def session_step(session, index, source, *, limit=4, error=None):
        args = [binary, "agent-session", "step", ledger, session, str(index), str(limit), driver, socket, image]
        events = [{"type": "text-delta", "id": "assistant", "text": f"```blood\n{source}\n```"},
                  {"type": "settle", "stopReason": "stop"}]
        response = subprocess.run(args, input=b"\n".join(json.dumps(event).encode() for event in events),
                                  capture_output=True, timeout=14)
        if error:
            assert response.returncode == 1 and not response.stdout and json.loads(response.stderr)["error"] == error, response
            return json.loads(response.stderr)
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    def session_status(session, *, error=None, journal=ledger):
        response = subprocess.run([binary, "agent-session", "status", journal, session], capture_output=True, timeout=14)
        if error:
            assert response.returncode == 1 and not response.stdout and json.loads(response.stderr)["error"] == error, response
            return
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    def session_wake(session, index, event, *, reason="waiting-event", error=None):
        response = subprocess.run([binary, "agent-session", "wake", ledger, session, str(index), reason, event],
                                  capture_output=True, timeout=14)
        if error:
            assert response.returncode == 1 and not response.stdout and json.loads(response.stderr)["error"] == error, response
            return json.loads(response.stderr)
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    def frame_for(session, index, phase, execution):
        return {"session": session, "frame": index, "phase": phase, "execution": execution}

    def session_view(session, index, phase, *, limit=4, pending=False):
        return {"session": session, "nextFrame": index, "phase": phase, "maxFrames": limit, "pending": pending}

    continued = {"status": "completed", "output": "continue logs\n", "transition": {"_tag": "continue"}}
    first = frame_for("train", 0, "ready", continued)
    session_status("train", error="agent_session_missing")
    absent_journal = root / "absent.sqlite"
    session_status("train", error="agent_session_missing", journal=absent_journal)
    assert not absent_journal.exists()
    session_step("train", 1, "agent-continue", error="agent_session_missing")
    session_step("train", 0, "agent-continue", limit=4097, error="invalid_agent_session_request")
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: session_step("train", 0, "agent-continue"), range(2))) == [first, first]
    assert session_status("train") == session_view("train", 1, "ready")
    session_status("unknown", error="agent_session_missing")
    before_rejections = (root / "calls").read_bytes()
    session_step("train", 2, "agent-frame", error="agent_frame_out_of_order")
    session_step("train", 1, "agent-frame", limit=5, error="agent_frame_budget_changed")
    session_step("train", 0, "agent-frame", error="replay_divergence")
    assert session_step("train", 0, "agent-continue") == first
    assert (root / "calls").read_bytes() == before_rejections

    # A crash or guest failure after recording the first proposal cannot advance the controller.
    (root / "agent-exit").touch()
    failed = session_step("train", 1, "agent-frame")
    assert failed == frame_for("train", 1, "ready", {"status": "program_failed", "output": ""})
    assert session_status("train") == session_view("train", 1, "ready", pending=True)
    chain = "agent-session/v1:" + hashlib.sha256(b"train").hexdigest()
    pending = journal_rows(chain, 1)
    assert pending[1] == (None,) and len(pending[0]) == 5
    session_step("train", 1, "agent-park", error="replay_divergence")
    (root / "agent-exit").unlink()

    # An abort between the receipt write and cursor update must roll both back.
    with sqlite3.connect(ledger) as writer:
        writer.execute("""CREATE TRIGGER fail_agent_publish BEFORE UPDATE ON code_agent_sessions
            WHEN OLD.session = 'train' BEGIN SELECT RAISE(ABORT, 'cursor rollback fixture'); END""")
    refusal = session_step("train", 1, "agent-frame", error="agent_session_journal_unavailable")
    assert refusal["sqliteCode"] != 0
    assert session_status("train") == session_view("train", 1, "ready", pending=True)
    assert journal_rows(chain, 1) == (pending[0], (5,))
    with sqlite3.connect(ledger) as writer:
        assert writer.execute("SELECT receipt FROM code_agent_frames WHERE session='train' AND frame=1").fetchone() == (None,)
        writer.execute("DROP TRIGGER fail_agent_publish")
    finished = frame_for("train", 1, "completed", frame)
    assert session_step("train", 1, "agent-frame") == finished
    assert session_status("train") == session_view("train", 2, "completed")
    assert journal_rows(chain, 1) == (pending[0], (5,))
    before_rejections = (root / "calls").read_bytes()
    assert session_step("train", 1, "agent-frame") == finished
    assert session_step("train", 0, "agent-continue") == first
    session_step("train", 2, "agent-frame", error="agent_session_closed")
    assert (root / "calls").read_bytes() == before_rejections

    parked = session_step("waiting", 0, "agent-park")
    assert parked["phase"] == "parked" and parked["execution"]["transition"]["reason"] == "waiting-event"
    waiting = {"frame": 0, "reason": "waiting-event", "message": "waiting for fixture"}
    assert session_status("waiting") == {**session_view("waiting", 1, "parked"), "waiting": waiting}
    session_step("waiting", 1, "agent-frame", error="agent_session_closed")
    before_wake = (root / "calls").read_bytes()
    session_wake("waiting", 0, "notification", reason="waiting-input", error="agent_park_mismatch")
    session_wake("waiting", 1, "notification", error="agent_park_mismatch")
    session_wake("unknown", 0, "notification", error="agent_session_missing")
    first_wake = {"session": "waiting", "frame": 0, "reason": "waiting-event", "event": "notification", "nextFrame": 1}
    assert session_wake("waiting", 0, "notification") == first_wake
    assert session_status("waiting") == session_view("waiting", 1, "ready")
    assert (root / "calls").read_bytes() == before_wake
    assert session_step("waiting", 0, "agent-park") == parked
    assert session_step("waiting", 1, "agent-park")["phase"] == "parked"
    assert session_wake("waiting", 0, "notification") == first_wake
    session_wake("waiting", 1, "notification", error="agent_wake_conflict")
    assert session_status("waiting") == {**session_view("waiting", 2, "parked"), "waiting": {**waiting, "frame": 1}}
    with sqlite3.connect(ledger) as writer:
        writer.execute("""CREATE TRIGGER fail_agent_wake BEFORE UPDATE ON code_agent_sessions
            WHEN OLD.session = 'waiting' BEGIN SELECT RAISE(ABORT, 'wake rollback fixture'); END""")
    session_wake("waiting", 1, "second", error="agent_session_journal_unavailable")
    assert session_status("waiting")["phase"] == "parked"
    with sqlite3.connect(ledger) as writer:
        assert writer.execute("SELECT event FROM code_agent_wakes WHERE session='waiting'").fetchall() == [("notification",)]
        writer.execute("DROP TRIGGER fail_agent_wake")
    contenders = ["second", "different"]
    def contend(event):
        response = subprocess.run([binary, "agent-session", "wake", ledger, "waiting", "1", "waiting-event", event],
                                  capture_output=True, timeout=14)
        return response.returncode, json.loads(response.stderr or response.stdout)
    with ThreadPoolExecutor(max_workers=2) as pool:
        winner, loser = sorted(pool.map(contend, contenders), key=lambda outcome: outcome[0])
    assert winner[0] == 0 and winner[1]["event"] in contenders
    assert loser == (1, {"error": "agent_wake_conflict"})
    assert session_step("waiting", 2, "agent-frame")["phase"] == "completed"
    assert session_wake("waiting", 1, winner[1]["event"]) == winner[1]
    assert session_status("waiting") == session_view("waiting", 3, "completed")

    session_step("budget-park", 0, "agent-park", limit=1)
    session_wake("budget-park", 0, "notification", error="agent_frame_budget_exhausted")
    assert session_status("budget-park")["phase"] == "parked"
    assert session_step("last", 0, "agent-continue", limit=1) == frame_for("last", 0, "exhausted", continued)
    assert session_status("last") == session_view("last", 1, "exhausted", limit=1)

    escaped = session_step("escapes", 0, "agent-escaped-output", limit=1)
    assert escaped["execution"]["output"] == ("\0" * 4095 + "\n") * 15 + "\0" * 4063 + "\n", escaped["execution"]["status"]
    assert session_step("escapes", 0, "agent-escaped-output", limit=1) == escaped

    with sqlite3.connect(ledger) as writer:
        writer.execute("UPDATE code_links SET completed=NULL WHERE chain=? AND link=1", (chain,))
    session_step("train", 1, "agent-frame", error="invalid_agent_session_journal")

    provider = root / "model-curl"
    provider.write_text(f"#!{sys.executable}\n" + r'''
import json
import os
from pathlib import Path
import sys
import time
root = Path(__file__).parent
assert "ANTHROPIC_API_KEY" not in os.environ
config = sys.stdin.read().splitlines()
assert config[0] == 'header = "x-api-key: fixture-agent-key"'
request = json.loads(json.loads(config[1].split(" = ", 1)[1]))
assert "tools" not in request and request["stream"]
mode = request["messages"][0]["content"][0]["text"]
with (root / "provider-calls").open("a") as calls:
    calls.write(mode + "\n")
if mode.startswith("drive-"):
    calls = (root / "provider-calls").read_text().splitlines().count(mode)
    if mode == "drive-auth" or mode == "drive-limit" or (mode == "drive-rate" and calls == 1):
        status = 401 if mode == "drive-auth" else 429
        sys.stdout.buffer.write(f"HTTP/1.1 {status} Error\r\nContent-Type: application/json\r\n\r\n{{}}".encode())
        sys.exit(0)
    if mode == "drive-network" and calls == 1:
        sys.exit(1)
    if mode == "drive-rate" and calls == 2:
        mode = "invalid"
    else:
        mode = "complete"
if mode == "held-provider":
    (root / "provider-issued").touch()
    deadline = time.monotonic() + 12
    while not (root / "provider-release").exists():
        assert time.monotonic() < deadline
        time.sleep(0.01)
source = "agent-frame" if mode == "complete" else "agent-continue"
output = "no fenced cell" if mode == "invalid" else f"```blood\n{source}\n```"
reason = "end_turn"
if mode == "drive":
    assert any("Blood Code Mode" in item["text"] for item in request["system"])
    last = request["messages"][-1]["content"][-1]["text"]
    if "woken by event" in last:
        assert '"notification-drive"' in last
        output = "```blood\nagent-frame\n```"
    elif "continue logs" in last:
        output = "```blood\nagent-park\n```"
    elif "corrected Blood cell" in last:
        assert request["messages"][-2]["role"] == "assistant"
        output = "```blood\nagent-continue\n```"
    else:
        assert last == "drive"
        output = "no fenced cell on the first try"
if mode == "refusal":
    reason = "refusal"
if mode == "compiler-retry":
    last = request["messages"][-1]["content"][-1]["text"]
    if "compiler rejected the Blood source" in last:
        assert "fixture compiler rejected the cell" in last
        output = "```blood\nagent-frame\n```"
    else:
        output = "```blood\nagent-bad-syntax\n```"
sys.stdout.buffer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n")
for e in [
    {"type": "message_start", "message": {"id": "test-reply", "usage": {"input_tokens": 11}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": output}},
    {"type": "content_block_stop", "index": 0},
    {"type": "message_delta", "delta": {"stop_reason": reason}},
    {"type": "message_stop"},
]:
    sys.stdout.buffer.write(b"data: " + json.dumps(e).encode() + b"\n\n")
sys.stdout.buffer.flush()
''')
    provider.chmod(0o700)

    def model_step(session, index, attempt, mode, *, error=None, pretty=False, image_id=image):
        request = {"modelId": "fixture", "params": {}, "system": [], "tools": [
            {"name": "ignored", "description": "unused", "parameters": {"type": "object"}},
        ], "messages": [{"role": "user", "content": [{"type": "text", "text": mode}]}]}
        body = json.dumps(request, sort_keys=pretty, indent=2 if pretty else None).encode()
        args = [binary, "agent-session", "model-step", ledger, session, str(index), "4", str(attempt), driver,
                socket, image_id, provider]
        response = subprocess.run(args, input=body, capture_output=True, timeout=19,
                                  env=dict(os.environ, ANTHROPIC_API_KEY="fixture-agent-key"))
        if error:
            assert response.returncode == 1 and not response.stdout and json.loads(response.stderr)["error"] == error, response
            return
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    model_step("bad-config", 0, 0, "first", image_id="mutable-image", error="unsupported")
    assert not (root / "provider-calls").exists()
    assert model_step("author", 0, 0, "first") == {"attempt": 0, "frame": frame_for("author", 0, "ready", continued)}
    before_replay = (root / "provider-calls").read_bytes()
    assert model_step("author", 0, 0, "first", pretty=True)["frame"]["phase"] == "ready"
    model_step("author", 0, 0, "changed", error="replay_divergence")
    model_step("author", 1, 1, "complete", error="agent_model_attempt_out_of_order")
    assert (root / "provider-calls").read_bytes() == before_replay
    assert model_step("author", 1, 0, "invalid") == {"attempt": 0, "error": "no_cell"}
    assert session_status("author") == {**session_view("author", 1, "ready"),
                                        "modelAttempt": {"attempt": 0, "phase": "rejected"}}
    session_step("author", 1, "agent-frame", error="agent_model_result_required")
    assert model_step("author", 1, 0, "invalid") == {"attempt": 0, "error": "no_cell"}
    assert model_step("author", 1, 1, "complete") == {"attempt": 1, "frame": frame_for("author", 1, "completed", frame)}
    assert session_status("author") == session_view("author", 2, "completed")

    # A replacement after the lease must fence the late response from the first provider process.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(model_step, "author-race", 0, 0, "held-provider", error="agent_model_attempt_closed")
        try:
            deadline = time.monotonic() + 9
            while not (root / "provider-issued").exists():
                assert time.monotonic() < deadline
                time.sleep(0.01)
            snapshot = session_status("author-race")
            assert snapshot["modelAttempt"]["phase"] == "issued" and snapshot["modelAttempt"]["retryAfterMsSinceEpoch"] > 0
            model_step("author-race", 0, 0, "held-provider", error="agent_model_attempt_pending")
            model_step("author-race", 0, 1, "complete", error="agent_model_attempt_pending")
            session_step("author-race", 0, "agent-frame", error="agent_model_result_required")
            with sqlite3.connect(ledger) as writer:
                writer.execute("UPDATE code_agent_model_attempts SET deadline_ms=1 WHERE session='author-race'")
            (root / "agent-exit").touch()
            assert model_step("author-race", 0, 1, "complete")["frame"]["execution"]["status"] == "program_failed"
            assert session_status("author-race") == {**session_view("author-race", 0, "ready", pending=True),
                "modelAttempt": {"attempt": 1, "phase": "accepted", "compilation": "validated"}}
        finally:
            (root / "provider-release").touch()
        pending.result(timeout=10)
    (root / "agent-exit").unlink()
    assert model_step("author-race", 0, 1, "complete")["frame"]["phase"] == "completed"
    with sqlite3.connect(ledger) as reader:
        assert reader.execute("SELECT attempt, phase FROM code_agent_model_attempts WHERE session='author-race' ORDER BY attempt").fetchall() == [
            (0, "issued"), (1, "accepted")]
    assert (root / "provider-calls").read_text().splitlines() == ["first", "invalid", "complete", "held-provider", "complete"]

    with sqlite3.connect(ledger) as writer:
        writer.execute("""CREATE TRIGGER fail_model_settlement BEFORE UPDATE ON code_agent_model_attempts
            WHEN OLD.session = 'author-rollback' BEGIN SELECT RAISE(ABORT, 'observation rollback fixture'); END""")
    before_guest = (root / "calls").read_bytes()
    model_step("author-rollback", 0, 0, "complete", error="agent_session_journal_unavailable")
    assert (root / "calls").read_bytes() == before_guest
    assert session_status("author-rollback")["modelAttempt"]["phase"] == "issued"
    with sqlite3.connect(ledger) as writer:
        assert writer.execute("SELECT observation FROM code_agent_model_attempts WHERE session='author-rollback'").fetchone() == (None,)
        writer.execute("DROP TRIGGER fail_model_settlement")
        writer.execute("UPDATE code_agent_model_attempts SET deadline_ms=1 WHERE session='author-rollback'")
    assert model_step("author-rollback", 0, 1, "complete")["frame"]["phase"] == "completed"

    def drive(session, mode, *, error=None, reasks=2):
        request = {"modelId": "fixture", "params": {}, "system": [], "tools": [],
                   "messages": [{"role": "user", "content": [{"type": "text", "text": mode}]}]}
        args = [binary, "agent-session", "drive", ledger, session, "4", str(reasks), driver, socket, image, provider]
        response = subprocess.run(args, input=json.dumps(request).encode(), capture_output=True, timeout=30,
                                  env=dict(os.environ, ANTHROPIC_API_KEY="fixture-agent-key"))
        if error:
            assert response.returncode != 0 and not response.stdout, response
            assert json.loads(response.stderr)["error"] == error, response
            return
        assert response.returncode == 0 and not response.stderr, response
        return json.loads(response.stdout)

    def check_drive_recovery():
        # A retry requires a fresh drive call. Provider failures do not spend
        # the author's correction allowance or change the request fingerprint.
        for mode, reason, turns in (("drive-rate", "rate_limited", 3), ("drive-network", "transport", 2)):
            failed = drive(mode, mode, reasks=1)
            assert failed["error"] == reason and failed["modelTurns"] == 1, failed
            assert (root / "provider-calls").read_text().splitlines().count(mode) == 1
            recovered = drive(mode, mode, reasks=1)
            assert recovered["phase"] == "completed" and recovered["modelTurns"] == turns, recovered
            assert drive(mode, mode, reasks=1) == recovered
            assert (root / "provider-calls").read_text().splitlines().count(mode) == turns
            with sqlite3.connect(ledger) as reader:
                ids = reader.execute("SELECT fingerprint FROM code_agent_model_attempts WHERE session=? ORDER BY attempt",
                                     (mode,)).fetchall()
                assert ids[0] == ids[1] and (turns == 2 or ids[1] != ids[2]), ids

        denied = drive("drive-auth", "drive-auth")
        assert denied["error"] == "authentication", denied
        assert drive("drive-auth", "drive-auth") == denied
        assert (root / "provider-calls").read_text().splitlines().count("drive-auth") == 1
        for issued in range(1, 10):
            rejected = drive("drive-limit", "drive-limit", reasks=0)
            expected = {"session": "drive-limit", "phase": "ready", "nextFrame": 0,
                        "error": "rate_limited", "modelTurns": min(issued, 8)}
            if issued >= 8:
                expected["modelAttemptsExhausted"] = True
            assert rejected == expected, rejected
            assert (root / "provider-calls").read_text().splitlines().count("drive-limit") == min(issued, 8)

        # Leave an unanswered attempt by rolling back settlement. A live lease
        # fences an exact repeat. An expired attempt never gets overwritten.
        with sqlite3.connect(ledger) as writer:
            writer.execute("""CREATE TRIGGER interrupt_drive BEFORE UPDATE ON code_agent_model_attempts
                WHEN OLD.session = 'lost-drive' BEGIN SELECT RAISE(ABORT, 'drive rollback'); END""")
        drive("lost-drive", "drive-lease", error="agent_session_journal_unavailable")
        drive("lost-drive", "drive-lease", error="agent_model_attempt_pending")
        with sqlite3.connect(ledger) as writer:
            writer.execute("DROP TRIGGER interrupt_drive")
            writer.execute("UPDATE code_agent_model_attempts SET deadline_ms=1 WHERE session='lost-drive'")
        drive("lost-drive", "complete", error="replay_divergence")
        resumed = drive("lost-drive", "drive-lease")
        assert resumed["phase"] == "completed" and resumed["modelTurns"] == 2, resumed
        assert drive("lost-drive", "drive-lease") == resumed
        assert (root / "provider-calls").read_text().splitlines().count("drive-lease") == 2
        with sqlite3.connect(ledger) as reader:
            assert reader.execute("SELECT attempt,phase FROM code_agent_model_attempts WHERE session='lost-drive' ORDER BY attempt").fetchall() == [
                (0, "issued"), (1, "accepted")]

    check_drive_recovery()
    count_before_drive = len((root / "provider-calls").read_text().splitlines())
    waiting_drive = drive("automatic", "drive")
    assert waiting_drive["phase"] == "parked" and waiting_drive["nextFrame"] == 2 and waiting_drive["modelTurns"] == 3
    assert (root / "provider-calls").read_text().splitlines()[count_before_drive:] == ["drive"] * 3
    before_guest = (root / "calls").read_bytes()
    assert drive("automatic", "drive") == waiting_drive
    assert (root / "calls").read_bytes() == before_guest
    assert len((root / "provider-calls").read_text().splitlines()) == count_before_drive + 3
    session_wake("automatic", 1, "notification-drive")
    finished_drive = drive("automatic", "drive")
    assert finished_drive == {"session": "automatic", "phase": "completed", "nextFrame": 3, "modelTurns": 4,
                              "frame": frame_for("automatic", 2, "completed", frame)}
    assert drive("automatic", "drive") == finished_drive
    assert (root / "provider-calls").read_text().splitlines()[count_before_drive:] == ["drive"] * 4
    refused_drive = drive("provider-refusal", "refusal")
    assert refused_drive == {"session": "provider-refusal", "phase": "ready", "nextFrame": 0, "modelTurns": 1,
                             "error": "output_truncated"}
    assert (root / "provider-calls").read_text().splitlines()[count_before_drive:] == ["drive"] * 4 + ["refusal"]

    (root / "agent-exit").touch()
    paused_drive = drive("drive-interrupted", "complete")
    assert paused_drive["phase"] == "ready" and paused_drive["nextFrame"] == 0
    assert paused_drive["frame"]["execution"]["status"] == "program_failed"
    calls_after_model = (root / "provider-calls").read_bytes()
    (root / "agent-exit").unlink()
    assert drive("drive-interrupted", "complete")["phase"] == "completed"
    assert (root / "provider-calls").read_bytes() == calls_after_model

    repaired = drive("compiled-drive", "compiler-retry")
    assert repaired == {"session": "compiled-drive", "phase": "completed", "nextFrame": 1, "modelTurns": 2,
                        "frame": frame_for("compiled-drive", 0, "completed", frame)}
    assert drive("compiled-drive", "compiler-retry") == repaired
    with sqlite3.connect(ledger) as reader:
        assert reader.execute("SELECT attempt, valid FROM code_agent_model_compiles WHERE session='compiled-drive' ORDER BY attempt").fetchall() == [
            (0, 0), (1, 1)]
        assert reader.execute("SELECT count(*) FROM code_agent_frames WHERE session='compiled-drive'").fetchone() == (1,)
    assert (root / "provider-calls").read_text().splitlines()[-2:] == ["compiler-retry", "compiler-retry"]

    with sqlite3.connect(ledger) as writer:
        writer.execute("""CREATE TRIGGER fail_compile_receipt BEFORE INSERT ON code_agent_model_compiles
            WHEN NEW.session = 'compile-rollback' BEGIN SELECT RAISE(ABORT, 'compiler rollback fixture'); END""")
    before_compile = len((root / "calls").read_text().splitlines())
    model_step("compile-rollback", 0, 0, "complete", error="agent_session_journal_unavailable")
    launched = [json.loads(line) for line in (root / "calls").read_text().splitlines()[before_compile:]]
    assert [args[-2] for args in launched if args[1] == "run"] == ["--validate"]
    assert session_status("compile-rollback")["modelAttempt"] == {"attempt": 0, "phase": "accepted"}
    with sqlite3.connect(ledger) as writer:
        assert writer.execute("SELECT count(*) FROM code_agent_frames WHERE session='compile-rollback'").fetchone() == (0,)
        writer.execute("DROP TRIGGER fail_compile_receipt")
    before_retry = (root / "provider-calls").read_bytes()
    assert model_step("compile-rollback", 0, 0, "complete")["frame"]["phase"] == "completed"
    assert (root / "provider-calls").read_bytes() == before_retry

    for variant in ("tool-short", "tool-long"):
        marker = root / variant
        marker.touch()
        durable(error="replay_divergence")
        marker.unlink()
        assert journal_rows() == completed

    (root / "tool-resource-stop").touch()
    assert durable() == {"status": "terminated", "output": ""}
    assert journal_rows() == completed
    (root / "tool-resource-stop").unlink()

    (root / "tool-null").touch()
    assert durable(chain="nullable") == recovered
    assert durable(chain="nullable") == recovered
    assert journal_rows("nullable") == (completed[0] + [(2, {"ordinal": 2, "ok": True, "value": None})], (3,))
    (root / "tool-null").unlink()

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda _: durable(chain="concurrent"), range(6)))
    assert outcomes == [recovered] * 6 and journal_rows("concurrent") == completed
    with ThreadPoolExecutor(max_workers=2) as pool:
        rivals = list(pool.map(lambda _: subprocess.run(durable_args(chain="racing-inputs"), input=b"tools-race",
                          capture_output=True, timeout=14), range(2)))
    assert sorted(rival.returncode for rival in rivals) == [0, 1], rivals
    assert any(rival.stderr and json.loads(rival.stderr)["error"] == "replay_divergence" for rival in rivals)
    rows, seal = journal_rows("racing-inputs")
    assert seal == (2,) and rows[0][1]["value"] in ("contender-0", "contender-1") and rows[1] == completed[0][1]

    # Leave a real SQLite hot rollback journal after pin but before the first
    # replay lookup. The writer connection must restore the committed replies.
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE recovery_payload (body TEXT NOT NULL)")
        db.executemany("INSERT INTO recovery_payload VALUES (?)", [("x" * 3000,)] * 96)
    (root / "tool-hot-wait").touch()
    process = subprocess.Popen(durable_args(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    writer = None
    try:
        process.stdin.write(b"tools-durable")
        process.stdin.close()
        deadline = time.monotonic() + 8
        while not (root / "tool-hot-ready").exists():
            assert time.monotonic() < deadline and process.poll() is None
            time.sleep(0.025)
        crash_code = (
            "import sqlite3,sys,time; from pathlib import Path; "
            "db=sqlite3.connect(sys.argv[1]); db.execute('PRAGMA cache_size=1'); "
            "db.execute('BEGIN IMMEDIATE'); db.execute('UPDATE recovery_payload SET body = ?', ('y'*3000,)); "
            "db.execute(\"UPDATE code_calls SET reply='corrupt' WHERE chain='demo' AND ordinal=0\"); "
            "db.execute('UPDATE recovery_payload SET body = ?', ('z'*3000,)); "
            "Path(sys.argv[2]).touch(); time.sleep(90)"
        )
        ready = root / "dirty-sqlite"
        writer = subprocess.Popen([sys.executable, "-c", crash_code, ledger, ready],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 5
        while not ready.exists():
            assert time.monotonic() < deadline and writer.poll() is None
            time.sleep(0.025)
        writer.kill()
        writer.wait(5)
        hot = Path(str(ledger) + "-journal")
        assert hot.stat().st_size > 512
        with hot.open("rb") as journal_file:
            assert journal_file.read(8) == bytes.fromhex("d9d505f920a163d7")
        (root / "tool-hot-resume").touch()
        assert process.wait(10) == 0 and not process.stderr.read(), process.returncode
        assert json.loads(process.stdout.read()) == recovered
        assert not hot.exists() and journal_rows() == completed
        with sqlite3.connect(ledger) as db:
            assert db.execute("SELECT DISTINCT substr(body, 1, 1) FROM recovery_payload").fetchall() == [("x",)]
    finally:
        for child in (writer, process):
            if child is not None:
                if child.poll() is None:
                    child.kill()
                    child.wait(5)
                child.stdout.close()
                child.stderr.close()
    (root / "tool-hot-wait").unlink()

    wrong = root / "outside.sqlite"
    with sqlite3.connect(wrong) as db:
        db.execute("CREATE TABLE outside (value INTEGER)")
    wrong.chmod(0o600)
    durable(file=wrong, error="invalid_tool_journal")
    with sqlite3.connect(wrong) as db:
        assert db.execute("SELECT name FROM sqlite_schema").fetchall() == [("outside",)]
    ledger.chmod(0o644)
    durable(error="invalid_tool_journal")
    ledger.chmod(0o600)
    with sqlite3.connect(ledger) as writer:
        writer.execute("UPDATE code_calls SET reply = 'malformed' WHERE chain = 'demo' AND ordinal = 0")
    durable(error="invalid_tool_journal")

print("Code Mode passed host admission, engine arguments, tool framing and grants, durable replay, output limits, and cleanup.")
