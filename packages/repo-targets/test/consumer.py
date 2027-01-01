"""Run the public examples as a separate no-capabilities Blood package."""
from pathlib import Path
import shutil
from subprocess import run
from tempfile import TemporaryDirectory


PACKAGE = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="repo-targets-consumer-") as scratch:
        root = Path(scratch)
        (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
        (root / "package.blood").write_text(
            'Package { name: "consumer", caps: [], deps: [Dep { name: "repo-targets" }] }\n'
        )
        for package in (PACKAGE, PACKAGE.parent / "targets"):
            target = root / "packages" / package.name
            shutil.copytree(package / "src", target / "src")
            shutil.copyfile(package / "package.blood", target / "package.blood")
        (root / "src").mkdir()
        blocks = (PACKAGE / "README.md").read_text().split("```blood\n")[1:]
        assert len(blocks) == 2
        source = "namespace demo;\n\n" + "\n".join(block.split("```", 1)[0] for block in blocks)
        (root / "src/example.blood").write_text(source)
        for mode in ("--guard", "--asan"):
            run(["blood", "test", "--offline", mode, "--engine", "native", "src"],
                cwd=root, check=True, timeout=150)


if __name__ == "__main__":
    main()
