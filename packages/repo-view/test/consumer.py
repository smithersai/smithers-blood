"""Build the README with zero capabilities, or write the synthetic demo to stdout."""
from pathlib import Path
import shutil
from subprocess import run
import sys
from tempfile import TemporaryDirectory

PACKAGE = Path(__file__).resolve().parents[1]


def main():
    preview = sys.argv[1:] == ["--preview"]
    assert preview or len(sys.argv) == 1
    with TemporaryDirectory(prefix="repo-view-consumer-") as scratch:
        root = Path(scratch)
        (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
        fields = 'entry: "preview.main", caps: [.Stdio]' if preview else "caps: []"
        (root / "package.blood").write_text(
            'Package { name: "consumer", ' + fields + ', deps: [Dep { name: "repo-view" }] }\n'
        )
        for package in (PACKAGE, PACKAGE.parent / "ui-styleguide"):
            target = root / "packages" / package.name
            shutil.copytree(package / "src", target / "src")
            shutil.copyfile(package / "package.blood", target / "package.blood")
        (root / "src").mkdir()
        if preview:
            shutil.copyfile(PACKAGE / "test/preview.blood.in", root / "src/main.blood")
            run(["blood", "run", "--offline"], cwd=root, check=True, timeout=180)
            return
        blocks = (PACKAGE / "README.md").read_text().split("```blood\n")[1:]
        assert len(blocks) == 2
        source = "namespace demo;\n\n" + "\n".join(block.split("```", 1)[0] for block in blocks)
        (root / "src/example.blood").write_text(source)
        for mode in ("--guard", "--asan"):
            run(["blood", "test", "--offline", mode, "--engine", "native", "src"],
                cwd=root, check=True, timeout=180)


if __name__ == "__main__":
    main()
