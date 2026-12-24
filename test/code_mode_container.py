"""Compile and run Blood programs through the actual gVisor-backed container boundary."""

import json
from pathlib import Path
import subprocess
import sys


binary, docker, socket, image = sys.argv[1:]
prefix = [Path(binary).resolve(), "code-mode", docker, socket, image]


def run(source):
    response = subprocess.run(prefix, input=source.encode(), capture_output=True, timeout=40)
    assert response.returncode == 0 and response.stderr == b"", response
    return json.loads(response.stdout)


hello = run('''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    std.sys.Stdio.println("from Blood Code Mode")
    0
}
''')
assert hello == {"status": "completed", "output": "from Blood Code Mode\n"}, hello

malformed = run("namespace cell; pub fn main() -> u8 { this is not Blood }")
assert malformed["status"] == "compile_failed" and malformed["output"], malformed

failed = run("namespace cell; pub fn main() -> u8 { 7 }")
assert failed["status"] == "program_failed", failed

full = run('''namespace cell;
pub fn main() -> u8 needs { std.sys.Stdio } {
    for _ in 0..5000u64 { std.sys.Stdio.println("a deliberately repeated line") }
    0
}
''')
assert full == {"status": "output_limit", "output": ""}, full

timed = run('''namespace cell;
pub fn main() -> u8 needs { std.sys.Clock } {
    std.sys.Clock.sleep(std.time.seconds(30))
    0
}
''')
assert timed["status"] in {"terminated", "timed_out"}, timed

remaining = subprocess.run([docker, f"--host=unix://{socket}", "container", "ls", "--all",
                            "--filter=name=smithers-code-", "--format={{.Names}}"],
                           capture_output=True, text=True, timeout=10, check=True)
assert remaining.stdout == "", remaining.stdout

print("gVisor Code Mode passed native compilation, execution, output limits, timeout, and cleanup.")
