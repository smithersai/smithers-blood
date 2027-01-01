"""Run the public example as a separate no-capabilities Blood package."""
from pathlib import Path
import shutil
from subprocess import run
from tempfile import TemporaryDirectory


PACKAGE = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="migrate-consumer-") as scratch:
        root = Path(scratch)
        (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
        (root / "package.blood").write_text(
            'Package { name: "consumer", caps: [], deps: [Dep { name: "migrate" }] }\n'
        )
        for package in (PACKAGE, PACKAGE.parent / "canonical"):
            target = root / "packages" / package.name
            shutil.copytree(package / "src", target / "src")
            shutil.copyfile(package / "package.blood", target / "package.blood")
        (root / "src").mkdir()
        example = (PACKAGE / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
        source = 'namespace demo;\ntest "inspect a synthetic snapshot" {\n' + example + "}\n"
        (root / "src/example.blood").write_text(source)
        for mode in ("--guard", "--asan"):
            run(["blood", "test", "--offline", mode, "--engine", "native", "src"],
                cwd=root, check=True, timeout=150)


if __name__ == "__main__":
    main()
