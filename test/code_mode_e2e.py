"""Drive the host CLI with a recorded container transport, without executing guest source."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
image = "sha256:" + "3" * 64
socket = "/var/run/docker.sock"

with tempfile.TemporaryDirectory(prefix="blood-code-mode-") as scratch:
    root = Path(scratch).resolve()
    driver = root / "docker"
    driver.write_text(f"#!{sys.executable}\n" + '''
import json
import os
from pathlib import Path
import sys

root = Path(__file__).parent
with (root / "calls").open("a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[2:]
if args[0] == "info":
    print("ready" if not (root / "unsupported").exists() else "unsupported")
elif args[:2] == ["image", "inspect"]:
    print("ready")
elif args[:2] == ["container", "rm"]:
    print(args[-1])
elif args[0] == "run":
    assert "BLOOD_CODE_MODE_HOST_FIXTURE" not in os.environ
    source = sys.stdin.buffer.read()
    size = {b"exact": 65536, b"overflow": 65537}.get(source)
    if size is not None:
        sys.stdout.buffer.write(b"X" * size)
    elif source == b"bad":
        print("fixture diagnostic")
        sys.exit(40)
    elif source == b"fail":
        sys.exit(41)
    else:
        sys.stdout.buffer.write(source)
else:
    sys.exit(125)
''')
    driver.chmod(0o700)

    def call(source, endpoint=socket, image_id=image):
        return subprocess.run([binary, "code-mode", driver, endpoint, image_id], input=source,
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

    for source, status, output in (
        (b"hello", "completed", "hello"),
        (b"exact", "completed", "X" * 65536),
        (b"overflow", "output_limit", ""),
        (b"bad", "compile_failed", "fixture diagnostic\n"),
        (b"fail", "program_failed", ""),
    ):
        result = call(source)
        assert result.returncode == 0 and result.stderr == b"", result
        assert json.loads(result.stdout) == {"status": status, "output": output}

    calls = [json.loads(line) for line in (root / "calls").read_text().splitlines()]
    assert all(args[0] == "--host=unix://" + socket for args in calls)
    launches = [args for args in calls if args[1] == "run"]
    assert len(launches) == 5
    names = []
    for args in launches:
        required = {"--runtime=runsc", "--network=none", "--read-only", "--pull=never", "--cap-drop=ALL",
                    "--security-opt=no-new-privileges", "--user=65532:65532", "--log-driver=none",
                    "--pids-limit=48", "--cgroupns=private", "--init"}
        assert required.issubset(args), args
        assert not any(arg.startswith(("--volume", "--mount", "--privileged")) for arg in args), args
        assert args[-5:] == [image, "--signal=KILL", "20s", "/bin/sh", "/opt/smithers-code/run"], args
        name = next(arg.removeprefix("--name=") for arg in args if arg.startswith("--name="))
        assert re.fullmatch(r"smithers-code-[\da-f]{64}", name), name
        names.append(name)
    removals = [args for args in calls if args[1:3] == ["container", "rm"]]
    assert len(set(names)) == len(names) and len(removals) == 1 and removals[0][-1] == names[2]

print("Code Mode passed host admission, engine arguments, output limits, and cleanup.")
