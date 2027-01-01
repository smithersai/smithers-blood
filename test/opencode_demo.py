"""Exercise the same disposable tour shipped with the Apple silicon kit."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

cli = Path(sys.argv[1]).resolve(strict=True)
source = Path(__file__).resolve().parents[1] / "examples/opencode/demo.sh"

with tempfile.TemporaryDirectory(prefix="Bloody Smithers demo ") as scratch:
    base = Path(scratch).resolve()
    kit = base / "Review kit"
    kit.mkdir()
    script = kit / "demo.sh"
    shutil.copyfile(source, script)
    temp = base / "Disposable work"
    temp.mkdir()
    home = base / "Unrelated checkout"
    home.mkdir()
    marker = home / "keep.txt"
    marker.write_text("untouched")
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "TMPDIR": str(temp), "LANG": "C"}

    def tour(**overrides):
        return subprocess.run(
            ["bash", script], cwd=home, env={**env, **overrides}, capture_output=True,
            encoding="utf-8", timeout=90, check=False,
        )

    missing = tour()
    assert missing.returncode == 2 and "BLOODY_CI" in missing.stderr
    assert not list(temp.iterdir())
    failed = tour(BLOODY_CI="/usr/bin/false")
    assert failed.returncode and not list(temp.iterdir())
    # Preserve Git settings from neither the invoking directory nor the host.
    run = tour(BLOODY_CI=str(cli), GIT_DIR=str(home / "unrelated.git"), GIT_WORK_TREE=str(home))
    assert run.returncode == 0, (run.stdout, run.stderr)
    trace = run.stdout
    first = re.search(r"Attached .*? · ([0-9a-f]{8})", trace)
    next_head = re.search(r"Speculative check · unsafe head ([0-9a-f]{8})", trace)
    assert first and next_head and first[1] != next_head[1], trace
    assert trace.count('No speculative tests ran') == 1, trace
    assert re.search(r"Safe head\s+none\s+not verified", trace), trace
    events = re.findall(r"^(\d+)\s+\S+\s+(\w+\.\w+)\s*$", trace, re.M)
    assert [int(seq) for seq, _ in events] == list(range(1, len(events) + 1)), trace
    assert [name for _, name in events].count("head.unsafe") == 2
    assert "Detached" in trace and "0 checkout files modified" in trace
    assert not list(temp.iterdir()) and list(home.iterdir()) == [marker]
    assert marker.read_text() == "untouched"
    print(f"Demo advanced two distinct heads, replayed {len(events)} events and cleaned up on success and failure.")
