"""Compile and run Blood programs through the actual gVisor-backed container boundary."""

import json
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import time


binary, docker, socket, image = sys.argv[1:]
prefix = [Path(binary).resolve(), "code-mode", docker, socket, image]


def run(source, tools=False):
    command = prefix + (["--tools"] if tools else [])
    response = subprocess.run(command, input=source.encode(), capture_output=True, timeout=50)
    assert response.returncode == 0 and response.stderr == b"", response
    return json.loads(response.stdout)


hello = run('''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    try { std.sys.Stdio.write_out(std.bytes.of_str("from Blood Code Mode\\n"))? } catch { _ => return 8 }
    0
}
''')
assert hello == {"status": "completed", "output": "from Blood Code Mode\n"}, hello

tool_fixture = Path(__file__).with_name("fixtures") / "code_mode_tools.blood.fixture"
called = run(tool_fixture.read_text(), tools=True)
assert called == {"status": "completed", "output": "three Blood tool replies verified\n"}, called

with tempfile.TemporaryDirectory(prefix="real-code-replay-") as scratch:
    ledger = Path(scratch).resolve() / "calls.sqlite"
    opts = ["--tools", "--journal", ledger, "--chain", "real-gvisor", "--link", "0"]
    for _ in range(2):
        durable = subprocess.run(prefix + opts, input=tool_fixture.read_bytes(), capture_output=True, timeout=50)
        assert durable.returncode == 0 and not durable.stderr, durable
        assert json.loads(durable.stdout) == called
    changed = subprocess.run(prefix + opts, input=tool_fixture.read_bytes() + b"\n", capture_output=True, timeout=20)
    assert changed.returncode == 1 and json.loads(changed.stderr) == {"error": "replay_divergence"}, changed

with tempfile.TemporaryDirectory(prefix="real-code-system-") as scratch:
    ledger = Path(scratch).resolve() / "calls.sqlite"
    opts = ["--system-tools", "--journal", ledger, "--chain", "real-system-tools", "--link", "0"]
    source = Path(__file__).with_name("fixtures").joinpath("code_mode_system.blood.fixture").read_bytes()
    start = time.time_ns() // 1_000_000
    first = subprocess.run(prefix + opts, input=source, capture_output=True, timeout=50)
    assert first.returncode == 0 and not first.stderr, first
    result = json.loads(first.stdout)
    assert result["status"] == "completed", result
    now, randomness = json.loads(result["output"])
    assert start <= now <= time.time_ns() // 1_000_000 and 0 <= randomness < 1
    second = subprocess.run(prefix + opts, input=source, capture_output=True, timeout=50)
    assert second.returncode == 0 and second.stdout == first.stdout and not second.stderr, second
    refused = subprocess.run(prefix + opts[:-1] + ["1"], input=b"""namespace cell;
pub fn main() -> u8 needs { std.sys.Clock } {
    std.sys.Clock.sleep(std.time.millis(1))
    0
}
""", capture_output=True, timeout=50)
    assert refused.returncode == 0 and not refused.stderr, refused
    failure = json.loads(refused.stdout)
    assert failure["status"] == "compile_failed" and "Clock" in failure["output"], failure
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT link,completed FROM code_links ORDER BY link").fetchall() == [(0, 2), (1, None)]
        assert db.execute("SELECT count(*) FROM code_calls WHERE link = 1").fetchone() == (0,)

malformed = run("namespace cell; pub fn main() -> u8 { this is not Blood }")
assert malformed["status"] == "compile_failed" and malformed["output"], malformed

failed = run("namespace cell; pub fn main() -> u8 { 7 }")
assert failed["status"] == "program_failed", failed

full = run('''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    for _ in 0..5000u64 {
        try { std.sys.Stdio.write_out(std.bytes.of_str("a deliberately repeated line\\n"))? } catch { _ => return 8 }
    }
    0
}
''')
assert full == {"status": "output_limit", "output": ""}, full

pause_source = '''namespace cell;
pub fn main() -> u8 needs { std.sys.Clock } {
    std.sys.Clock.sleep(std.time.seconds(30))
    0
}
'''
timed = run(pause_source)
assert timed["status"] in {"terminated", "timed_out"}, timed

def engine(*args):
    return subprocess.run([docker, f"--host=unix://{socket}", *args], capture_output=True, text=True,
                          timeout=6, check=True).stdout

def containers():
    return engine("container", "ls", "--all", "--filter=label=org.smithers.code-mode=true", "--format={{.Names}}").splitlines()

assert containers() == []
client = subprocess.Popen(prefix, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
try:
    client.stdin.write(pause_source.encode())
    client.stdin.close()
    deadline = time.monotonic() + 10
    while True:
        if names := containers():
            assert len(names) == 1
            config = json.loads(engine("container", "inspect", names[0]))[0]
            if config["State"]["Running"]:
                break
        assert time.monotonic() < deadline and client.poll() is None
        time.sleep(0.05)
    host = config["HostConfig"]
    assert host["Runtime"] == "runsc" and host["NetworkMode"] == "none" and host["ReadonlyRootfs"]
    assert host["Memory"] == host["MemorySwap"] == 536870912
    assert host["NanoCpus"] == 1000000000 and host["PidsLimit"] == 48
    assert sorted(host["Tmpfs"]) == ["/tmp", "/work"]
    assert not any(mount["Type"] == "bind" for mount in config["Mounts"])
    assert config["Config"]["User"] == "65532:65532"
    client.kill()
    client.wait(6)
    deadline = time.monotonic() + 10
    while containers():
        assert time.monotonic() < deadline, "watchdog did not remove the container after the client died"
        time.sleep(0.05)
finally:
    if client.poll() is None:
        client.kill()
        client.wait(5)
    client.stdout.close()
    client.stderr.close()

print("gVisor Code Mode passed compilation, execution, applied container policy, timeout, and cleanup after client death.")
