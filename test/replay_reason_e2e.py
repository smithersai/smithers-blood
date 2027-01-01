"""Exercise the installed offline reason reader with synthetic diagnostic inputs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
calls = 0
sentinel = "SYNTHETIC-VALUE-ONLY"
limit = 1024 * 1024


def cli(data, *args, status=0):
    global calls
    if isinstance(data, dict):
        data = json.dumps(data, ensure_ascii=False)
    if isinstance(data, str):
        data = data.encode()
    result = subprocess.run([binary, "replay", "reason", *args], input=data, cwd=work,
                            capture_output=True, timeout=20)
    calls += 1
    assert sentinel.encode() not in result.stdout + result.stderr, calls
    assert not list(Path(work).iterdir()), calls
    assert result.returncode == status, (calls, result.returncode, result.stderr[:128])
    if status:
        assert not result.stdout and result.stderr
        return
    assert not result.stderr
    if "--help" in args:
        assert b"replay reason" in result.stdout and b"--printed" in result.stdout
        return
    assert result.stdout.endswith(b"\n") and result.stdout.count(b"\n") == 1
    row = json.loads(result.stdout)
    assert isinstance(row["error"], str)
    assert len(row["error"].encode("utf-16-le")) <= 400
    assert set(row) <= {"error", "exitCode", "command"}
    return row


with tempfile.TemporaryDirectory(prefix="bloody-replay-") as work:
    cli(b"", "--help")
    assert cli(dict(stderr="error: first\nmake: *** [build] Error 1", stdout="", exitCode=2)) == {
        "error": "error: first", "exitCode": 2}
    assert cli(dict(stderr="sh: compiler: command not found", stdout="", exitCode=127)) == {
        "error": "`compiler` is not installed on this machine", "exitCode": 127}
    assert cli(dict(stderr="", stdout="")) == {"error": "it printed nothing"}
    assert cli(dict(stderr="", stdout="error: 🩸" + "🩸" * 300))["error"].endswith("🩸")
    assert cli(dict(stderr="error: earlier\nsmithers-ci: stopped", stdout="fatal: late"))["error"] == "smithers-ci: stopped"
    assert cli(dict(stderr="\x1b[31merror: API_TOKEN=" + sentinel + "\x1b[0m", stdout=""))["error"] == "error: [withheld]"
    nix = "error: evaluation aborted with the following error message: '"
    assert cli(dict(stderr=nix, stdout="other output"))["error"] == nix
    assert cli(dict(stderr=nix + "\n  missing package\n'", stdout=""))["error"] == "Nix evaluation aborted: missing package"
    assert cli("plain error\nlater", "--printed") == {"error": "plain error"}
    assert cli("x" * limit, "--printed") == {"error": "x" * 200}
    for system, expected in [("--linux", 138), ("--darwin", 158)]:
        header = "command failed (exit -1): /bin/sh -c test\nthe tool was terminated by SIGUSR1"
        assert cli(header, "--printed", system) == {"error": "it printed nothing", "exitCode": expected, "command": "test"}
    record = dict(_tag="smithers-build/ExecError", argv=["bash", "-e", "-c", "touch SHOULD_NOT_EXIST"],
                  exitCode=1, stderr="fatal: sample", stdout="")
    assert cli(record, "--printed") == {"command": "touch SHOULD_NOT_EXIST", "exitCode": 1, "error": "fatal: sample"}
    ambiguous = json.dumps(record)[:-1] + ', "exitCode":2}'
    for text in [ambiguous, '{"_tag":"smithers-build/ExecError"}', '{"invalid":']:
        assert cli(text, "--printed") == {"error": "unreadable execution failure"}

    # The stream form validates the original bytes, even for escaped names.
    for invalid in [b"", b"\xff", b"[]", b"{}", b"null", b" " * (limit + 1),
                    r'{"stderr":"a","std\u0065rr":"b","stdout":""}',
                    r'{"stderr":"\ud800","stdout":""}', dict(stderr="", stdout=1),
                    dict(stderr="", stdout="", other=sentinel),
                    *(dict(stdout=sentinel, stderr="", exitCode=v) for v in
                      [None, "3", True, 1.5, 9007199254740992, -9007199254740992])]:
        cli(invalid, status=2)
    cli(b"x" * (limit + 1), "--printed", status=2)
    for args in [("--linux",), ("--printed", "--windows"), ("--printed", "--linux", "--darwin"), ("--run",)]:
        cli(b"", *args, status=2)

print(f"Replay diagnostics passed {calls} offline checks with inert command text")
