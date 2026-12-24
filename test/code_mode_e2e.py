"""Drive the host CLI with a recorded container transport, without executing guest source."""

import json
import os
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
    live = root / args[-1]
    if live.exists():
        os.kill(int(live.read_text()), signal.SIGTERM)
        live.unlink()
    print(args[-1])
elif args[0] == "run":
    assert "BLOOD_CODE_MODE_HOST_FIXTURE" not in os.environ
    if args[-2] == "--tools":
        source = sys.stdin.buffer.read(int(args[-1]))
        assert len(source) == int(args[-1])

        def send(line):
            os.write(1, line + b"\n")

        def request(flow, value):
            send(b"@smithers.call " + json.dumps({"flow": flow, "input": value}).encode())
            return json.loads(sys.stdin.buffer.readline())

        if source == b"tools-no-header":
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
    tool_status(b"tools-no-header", "protocol_failed")
    for scenario in (b"tools-overflow", b"tools-nonutf8", b"tools-unpaired", b"tools-missing",
                     b"tools-ordinal", b"tools-unterminated"):
        tool_status(scenario, "protocol_failed", "")

print("Code Mode passed host admission, engine arguments, tool framing and grants, output limits, and cleanup.")
