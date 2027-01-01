"""Feed real TypeScript observations to the Blood implementation as data."""

import json
from pathlib import Path
import shutil
from subprocess import run
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[1]


def main():
    report = json.load(sys.stdin)
    rows = report["traces"]
    if len(report["messages"]) != 65:
        raise ValueError("Incomplete classifier inputs")
    if len(rows) != 109 or len({row["label"] for row in rows}) != len(rows):
        raise ValueError("Incomplete reference input")
    with TemporaryDirectory(prefix="mcp-reference-") as temporary:
        root = Path(temporary)
        for package in ("canonical", "mcp"):
            source = PACKAGES / package
            target = root / "packages" / package
            shutil.copytree(source / "src", target / "src")
            shutil.copy(source / "package.blood", target)
        (root / "workspace.blood").write_text(
            'Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n'
        )
        # Only this temporary test reads fixture data. The public package
        # and all regular native tests retain their zero-capability manifest.
        manifest = root / "packages/mcp/package.blood"
        manifest.write_text(manifest.read_text().replace("caps: []", "caps: []\n    test_caps: [.Fs]"))
        (root / "sessions.json").write_text(json.dumps(report, ensure_ascii=False))
        test = "packages/mcp/src/differential_tests.blood"
        shutil.copy(HERE / "differential.blood.in", root / test)
        run(["blood", "lint", test], check=True, cwd=root)
        run(["blood", "test", "--offline", "--guard", "--engine", "native", test], check=True, cwd=root)
    print("matched", len(rows), "Smithers session outcomes,", sum(len(r["frames"]) for r in rows),
          "outbound frames and their timeouts,", len(report["messages"]), "RPC classifications")


if __name__ == "__main__":
    main()
