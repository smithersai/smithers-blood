"""Render native components outside the workspace. Optionally compare a React transcript."""
from pathlib import Path
from hashlib import sha256
import json
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
packages = here.parents[1]


def check(root):
    for name in ("ui", "ui-css", "ui-styleguide", "canonical"):
        dest = root / "packages" / name
        shutil.copytree(packages / name / "src", dest / "src")
        shutil.copy(packages / name / "package.blood", dest)
    (root / "src").mkdir()
    (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
    (root / "package.blood").write_text(
        'Package { name: "sample", entry: "sample.main", caps: [.Stdio], deps: [Dep { name: "ui" }] }\n')
    shutil.copy(here / "consumer.blood.in", root / "src" / "main.blood")
    example = (here.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
    (root / "src" / "example.blood").write_text(example)
    subprocess.run(["blood", "test", "--guard", "--engine", "native", "src"], cwd=root, check=True)
    subprocess.run(["blood", "build", "--dev", "sample.main", "-o", "render"], cwd=root, check=True)
    rows = json.loads(subprocess.check_output([root / "render"], cwd=root))
    assert len(rows) == 339 and all(row and "<a>" not in row for row in rows)
    digest = sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    assert digest == "ee132f5321aba04d959429fe196ac3a9cd8f6e7cb4c6b769a71022724ad9bd3f", digest
    if sys.argv[1:] == ["--oracle"]:
        expected = json.load(sys.stdin)
        assert len(expected) == len(rows)
        diff = [(i, a, b) for i, (a, b) in enumerate(zip(expected, rows)) if a != b]
        if diff:
            raise AssertionError((len(diff), diff[0]))
        print(f"Matched {len(rows)} React server renders byte for byte.")
    else:
        print(f"Rendered {len(rows)} component combinations from an independent package.")


with tempfile.TemporaryDirectory() as tmp:
    check(Path(tmp))
