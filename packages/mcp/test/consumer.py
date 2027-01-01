"""Build an independent Blood consumer against public packages, entirely offline."""

from pathlib import Path
import shutil
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[1]


def main():
    example = (HERE.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
    if example not in (HERE / "ci.blood.in").read_text():
        raise ValueError("README example must match the independent consumer")
    with TemporaryDirectory(prefix="mcp-client-") as temporary:
        root = Path(temporary)
        for package in ("canonical", "mcp", "ci/api"):
            source = PACKAGES / package
            target = root / "packages" / package
            shutil.copytree(source / "src", target / "src")
            shutil.copy(source / "package.blood", target)
        (root / "workspace.blood").write_text(
            'Workspace { members: [".", "packages/canonical", "packages/mcp", "packages/ci/api"], toolchain: "0.0.30" }\n'
        )
        (root / "package.blood").write_text("""Package {
    name: "mcp-consumer"
    caps: []
    deps: [Dep { name: "mcp" }, Dep { name: "ci.api" }]
}
""")
        (root / "src").mkdir()
        code = (HERE / "ci.blood.in").read_text()
        example = (HERE.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
        if not example.strip() or code.count(example) != 1:
            raise SystemExit("The MCP tutorial and executable consumer disagree")
        (root / "src/ci.blood").write_text(code)
        run(["blood", "check", "--all-errors", "src"], check=True, cwd=root)
        run(["blood", "lint", "src"], check=True, cwd=root)
        for mode in ("--guard", "--asan"):
            run(["blood", "test", "--offline", mode, "--engine", "native", "src"], check=True, cwd=root)


if __name__ == "__main__":
    main()
