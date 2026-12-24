"""Compile and run Blood programs through the actual gVisor-backed container boundary."""

import hashlib
import json
import os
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


hello_source = '''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    try { std.sys.Stdio.write_out(std.bytes.of_str("from Blood Code Mode\\n"))? } catch { _ => return 8 }
    0
}
'''
hello = run(hello_source)
assert hello == {"status": "completed", "output": "from Blood Code Mode\n"}, hello

validation_source = b'''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    let _ = cell.ctx.Client.new()
    std.sys.Stdio.eprintln("This would print if the program ran")
    7
}
'''
validated = subprocess.run(prefix + ["--validate"], input=validation_source, capture_output=True, timeout=50)
assert validated.returncode == 0 and not validated.stderr, validated
assert json.loads(validated.stdout) == {"status": "validated", "output": ""}
invalid = subprocess.run(prefix + ["--validate"], input=b"namespace cell; pub fn main() -> u8 { invalid syntax }",
                         capture_output=True, timeout=50)
assert invalid.returncode == 0 and not invalid.stderr, invalid
assert json.loads(invalid.stdout)["status"] == "compile_failed" and json.loads(invalid.stdout)["output"]
executed = run(validation_source.decode(), tools=True)
assert executed == {"status": "program_failed", "output": "This would print if the program ran\n"}, executed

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

    module, definitions = tool_fixture.read_text().strip("\n").split("\n", 1)
    text = f"This cell uses the read-only catalog.\n```blood\n{module}\n```\n```blood\n{definitions}\n```"
    proposal = [
        {"type": "text-delta", "id": "cell", "text": text},
        {"type": "settle", "stopReason": "stop"},
    ]
    model_opts = ["--model-turn", "--journal", ledger, "--chain", "model-gvisor", "--link", "0"]
    for _ in range(2):
        payload = b"\n".join(json.dumps(event).encode() for event in proposal)
        authored = subprocess.run(prefix + model_opts, input=payload, capture_output=True, timeout=50)
        assert authored.returncode == 0 and not authored.stderr, authored
        assert json.loads(authored.stdout) == called
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT completed FROM code_links WHERE chain='model-gvisor'").fetchall() == [(3,)]

    frame_source = Path(__file__).with_name("fixtures").joinpath("code_mode_agent_frame.blood.fixture").read_text()
    frame_events = [
        {"type": "text-delta", "id": "frame", "text": "```blood\n" + frame_source.strip("\n") + "\n```"},
        {"type": "settle", "stopReason": "stop"},
    ]
    frame_args = ["--model-frame", "--journal", ledger, "--chain", "frame-gvisor", "--link", "0"]
    frame_payload = b"\n".join(json.dumps(event).encode() for event in frame_events)
    for _ in range(2):
        frame = subprocess.run(prefix + frame_args, input=frame_payload, capture_output=True, timeout=50)
        assert frame.returncode == 0 and not frame.stderr, frame
        assert json.loads(frame.stdout) == {"status": "completed", "output": "frame resolved\n",
            "transition": {"_tag": "complete", "output": "fixture finished", "value": {"verified": True}}}
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT completed FROM code_links WHERE chain='frame-gvisor'").fetchone() == (3,)
        rows = db.execute("SELECT reply FROM code_calls WHERE chain='frame-gvisor' ORDER BY ordinal").fetchall()
        assert [json.loads(row[0])["error"]["code"] for row in rows[1:]] == ["run_completed", "run_completed"]

    session_prefix = [prefix[0], "agent-session", "step", ledger, "session-gvisor"]
    hello_events = [
        {"type": "text-delta", "id": "hello", "text": "```blood\n" + hello_source + "```"},
        {"type": "settle", "stopReason": "stop"},
    ]
    hello_payload = b"\n".join(json.dumps(event).encode() for event in hello_events)
    receipts = []
    for index, payload in [(0, hello_payload), (1, frame_payload)]:
        command = session_prefix + [str(index), "4", docker, socket, image]
        response = subprocess.run(command, input=payload, capture_output=True, timeout=50)
        assert response.returncode == 0 and not response.stderr, response
        receipts.append((command, payload, response.stdout))
    assert json.loads(receipts[0][2]) == {"session": "session-gvisor", "frame": 0, "phase": "ready",
        "execution": {**hello, "transition": {"_tag": "continue"}}}
    assert json.loads(receipts[1][2]) == {"session": "session-gvisor", "frame": 1, "phase": "completed",
        "execution": json.loads(frame.stdout)}
    for command, payload, prior in receipts:
        retry = subprocess.run(command, input=payload, capture_output=True, timeout=20)
        assert retry.returncode == 0 and retry.stdout == prior and not retry.stderr, retry
    status = subprocess.run([prefix[0], "agent-session", "status", ledger, "session-gvisor"],
                            capture_output=True, timeout=20)
    assert status.returncode == 0 and not status.stderr, status
    assert json.loads(status.stdout) == {"session": "session-gvisor", "maxFrames": 4,
        "phase": "completed", "nextFrame": 2, "pending": False}
    chain = "agent-session/v1:" + hashlib.sha256(b"session-gvisor").hexdigest()
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT link, completed FROM code_links WHERE chain=? ORDER BY link", (chain,)).fetchall() == [(0, 0), (1, 3)]

    wait_source = '''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    let client = cell.ctx.Client.new()
    try {
        let result = client.park(.WaitingEvent, "native input event")?
        if !result.ok { return 3 }
    } catch { _ => return 4 }
    0
}
'''
    wait_payload = b"\n".join(json.dumps(event).encode() for event in [
        {"type": "text-delta", "id": "wait", "text": "```blood\n" + wait_source + "```"},
        {"type": "settle", "stopReason": "stop"},
    ])
    parked_args = [prefix[0], "agent-session", "step", ledger, "wait-gvisor"]
    paused = subprocess.run(parked_args + ["0", "2", docker, socket, image], input=wait_payload,
                            capture_output=True, timeout=50)
    assert paused.returncode == 0 and not paused.stderr, paused
    assert json.loads(paused.stdout)["phase"] == "parked"
    wake_args = [prefix[0], "agent-session", "wake", ledger, "wait-gvisor", "0", "waiting-event", "event-1"]
    wake = subprocess.run(wake_args, capture_output=True, timeout=20)
    assert wake.returncode == 0 and not wake.stderr, wake
    resumed = subprocess.run(parked_args + ["1", "2", docker, socket, image], input=frame_payload,
                             capture_output=True, timeout=50)
    assert resumed.returncode == 0 and not resumed.stderr, resumed
    assert json.loads(resumed.stdout)["execution"] == json.loads(frame.stdout)
    retry = subprocess.run(wake_args, capture_output=True, timeout=20)
    assert retry.returncode == 0 and retry.stdout == wake.stdout and not retry.stderr, retry

    provider = ledger.parent / "provider-fixture"
    counter = ledger.parent / "model-posts"
    response = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n" + b"".join(
        b"data: " + json.dumps(event).encode() + b"\n\n" for event in [
            {"type": "message_start", "message": {"id": "real-frame-fixture"}},
            {"type": "content_block_start", "index": 0,
             "content_block": {"type": "text", "text": frame_events[0]["text"]}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
            {"type": "message_stop"},
        ])
    provider.write_text(f"#!{sys.executable}\n" + f'''
from pathlib import Path
import json
import os
import sys
assert 'ANTHROPIC_API_KEY' not in os.environ
lines = sys.stdin.read().splitlines()
assert lines[0] == 'header = "x-api-key: fixture-agent-key"'
body = json.loads(json.loads(lines[1].split(' = ', 1)[1]))
assert body['stream'] and 'tools' not in body
with Path({str(counter)!r}).open('ab') as entries:
    entries.write(b'provider called\\n')
sys.stdout.buffer.write({response!r})
sys.stdout.buffer.flush()
''')
    provider.chmod(0o700)
    request = json.dumps({"modelId": "fixture", "system": [], "params": {}, "tools": [],
                          "messages": [{"role": "user", "content": [{"type": "text", "text": "produce the fixture"}]}]}).encode()
    model_args = [prefix[0], "agent-session", "model-step", ledger, "live-gvisor", "0", "2", "0", docker, socket, image, provider]
    env = dict(os.environ, ANTHROPIC_API_KEY="fixture-agent-key")
    first = subprocess.run(model_args, input=request, env=env, capture_output=True, timeout=50)
    assert first.returncode == 0 and not first.stderr, first
    assert json.loads(first.stdout) == {"attempt": 0, "frame": {"session": "live-gvisor", "frame": 0,
        "phase": "completed", "execution": json.loads(frame.stdout)}}
    env.pop("ANTHROPIC_API_KEY")
    held = subprocess.run(model_args, input=request, env=env, capture_output=True, timeout=20)
    assert held.returncode == 0 and held.stdout == first.stdout and not held.stderr, held
    assert counter.read_bytes() == b"provider called\n"

    drive_args = [prefix[0], "agent-session", "drive", ledger, "drive-gvisor", "2", "1", docker, socket, image, provider]
    env["ANTHROPIC_API_KEY"] = "fixture-agent-key"
    drove = subprocess.run(drive_args, input=request, env=env, capture_output=True, timeout=50)
    assert drove.returncode == 0 and not drove.stderr, drove
    assert json.loads(drove.stdout) == {"session": "drive-gvisor", "modelTurns": 1, "nextFrame": 1, "phase": "completed",
        "frame": {"session": "drive-gvisor", "frame": 0, "phase": "completed", "execution": json.loads(frame.stdout)}}
    env.pop("ANTHROPIC_API_KEY")
    replay = subprocess.run(drive_args, input=request, env=env, capture_output=True, timeout=20)
    assert replay.returncode == 0 and replay.stdout == drove.stdout and not replay.stderr, replay
    assert counter.read_bytes() == b"provider called\n" * 2

    rejected_source = "```blood\nnamespace cell; pub fn main() -> u8 { compiler fixture invalid }\n```"
    rejected = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n" + b"".join(
        b"data: " + json.dumps(event).encode() + b"\n\n" for event in [
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": rejected_source}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
            {"type": "message_stop"},
        ])
    original = provider.read_text()
    provider.write_text(original.replace(f"sys.stdout.buffer.write({response!r})",
        f"sys.stdout.buffer.write({response!r} if 'Compiler diagnostics' in body['messages'][-1]['content'][-1]['text'] else {rejected!r})"))
    correction_args = [prefix[0], "agent-session", "drive", ledger, "repair-gvisor", "2", "1", docker, socket, image, provider]
    env["ANTHROPIC_API_KEY"] = "fixture-agent-key"
    corrected = subprocess.run(correction_args, input=request, env=env, capture_output=True, timeout=55)
    assert corrected.returncode == 0 and not corrected.stderr, corrected
    assert json.loads(corrected.stdout) == {"session": "repair-gvisor", "modelTurns": 2, "nextFrame": 1, "phase": "completed",
        "frame": {"session": "repair-gvisor", "frame": 0, "phase": "completed", "execution": json.loads(frame.stdout)}}
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT attempt, valid FROM code_agent_model_compiles WHERE session='repair-gvisor' ORDER BY attempt").fetchall() == [
            (0, 0), (1, 1)]
    env.pop("ANTHROPIC_API_KEY")
    corrected_replay = subprocess.run(correction_args, input=request, env=env, capture_output=True, timeout=20)
    assert corrected_replay.returncode == 0 and corrected_replay.stdout == corrected.stdout and not corrected_replay.stderr, corrected_replay
    assert counter.read_bytes() == b"provider called\n" * 4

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

with tempfile.TemporaryDirectory(prefix="real-code-run-status-") as scratch:
    home = Path(scratch).resolve()
    ledger, state, policy = home / "calls.sqlite", home / "state.sqlite", home / "policy.json"
    fixtures = Path(__file__).with_name("fixtures")
    with sqlite3.connect(state) as db:
        db.executescript((fixtures / "run_store_v1001.sql").read_text())
        db.executescript((fixtures / "run_store_v1003.sql").read_text())
        db.execute("""INSERT INTO flows_runs (run_id, status, created_at_ms, state_json)
            VALUES ('fixture-run', 'pending', 0, '{"privateFixture":"not a status field"}')""")
    policy.write_text('{"rules":[]}')
    source = (fixtures / "code_mode_run_status.blood.fixture").read_bytes()
    opts = ["--run-status-tools", "--journal", ledger, "--chain", "real-run-status", "--link", "0",
            "--state", state, "--policy", policy]
    approval = subprocess.run(prefix + opts, input=source, capture_output=True, timeout=50)
    assert approval.returncode == 0 and not approval.stderr, approval
    assert json.loads(approval.stdout) == {"status": "approval_required", "output": ""}
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT completed FROM code_links").fetchone() == (None,)
        assert db.execute("SELECT ordinal FROM code_calls").fetchall() == [(0,)]
    policy.write_text(json.dumps({
        "rules": [{"effect": "allow", "pattern": {"action": "fs:read", "resource": str(state)}}],
    }))
    allowed = subprocess.run(prefix + opts, input=source, capture_output=True, timeout=50)
    assert allowed.returncode == 0 and not allowed.stderr, allowed
    report = json.loads(allowed.stdout)
    assert report["status"] == "completed", report
    assert json.loads(report["output"]) == {"runId": "fixture-run", "status": "pending"}
    with sqlite3.connect(ledger) as db:
        evidence = db.execute("SELECT ordinal, substr(policy_digest, 1, 64) FROM code_call_policies").fetchall()
        assert len(evidence) == 1 and evidence[0][0] == 1 and len(evidence[0][1]) == 64
    with sqlite3.connect(state) as db:
        db.execute("UPDATE flows_runs SET status = 'completed' WHERE run_id = 'fixture-run'")
    again = subprocess.run(prefix + opts, input=source, capture_output=True, timeout=50)
    assert again.returncode == 0 and not again.stderr and again.stdout == allowed.stdout, again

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
