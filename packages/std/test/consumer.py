"""Check search and editing examples in a clean workspace with no host effects."""
from pathlib import Path
import shutil
from subprocess import run
from tempfile import TemporaryDirectory

PACKAGE = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="std-consumer-") as scratch:
        root = Path(scratch)
        (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
        (root / "package.blood").write_text('Package { name: "search-demo", caps: [], '
                                            'deps: [Dep { name: "smithers-std" }] }\n')
        shutil.copytree(PACKAGE / "src", root / "packages/std/src")
        shutil.copyfile(PACKAGE / "package.blood", root / "packages/std/package.blood")
        (root / "src").mkdir()
        for page, label in [("README.md", "search"), ("EDITING.md", "edit")]:
            example = (PACKAGE / page).read_text().split("```blood\n", 1)[1].split("```", 1)[0]
            (root / "src" / f"{label}.blood").write_text(
                f'namespace demo;\ntest "guide {label}" {{\n' + example + '}\n'
            )
        for mode in ("--guard", "--asan"):
            run(["blood", "test", "--offline", mode, "--engine", "native", "src"], cwd=root,
                check=True, timeout=100)


if __name__ == "__main__":
    main()
