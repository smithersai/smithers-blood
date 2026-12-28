"""Check the pinned workflow tools before fetching packages or building."""
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile


def check_tool(executable, *accepted):
    output = subprocess.check_output(
        [executable, "--version"], stderr=subprocess.STDOUT, timeout=10, text=True
    ).strip()
    if " ".join(output.split()[:2]) not in accepted:
        raise SystemExit(f"Expected {accepted[0]}, got {output!r} from {executable}")
    print(output)


system, arch, jj = sys.argv[1:]
if (platform.system(), platform.machine()) != (system, arch):
    raise SystemExit(
        f"Expected {system} {arch}, got {platform.system()} {platform.machine()}"
    )
check_tool("blood", "blood 0.0.19")
# The official jj binaries append the commit they were built from.
check_tool(jj, "jj 0.39.0", "jj 0.39.0-d9689cd9b51b4139d2842fcf6c30f65f4eed8cd1")

# The CLI refuses a symlink in any ancestor of the state database.
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    if root != root.resolve():
        raise SystemExit(f"Use a physical TMPDIR for SQLite tests: {root.resolve()}")
    db = sqlite3.connect(root / "state.sqlite")
    try:
        db.execute("CREATE TABLE probe (n INTEGER)")
    finally:
        db.close()
print(f"{system} {arch}, SQLite {sqlite3.sqlite_version}, disposable state directory OK")
