"""Build and dispatch the same flow.blood through an unprivileged external router."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[2]


def test(root):
    for name in ("fs", "registry", "canonical", "plan", "std", "codemode", "ci/search"):
        src = PACKAGES / name
        dst = root / "packages" / name
        shutil.copytree(src / "src", dst / "src")
        shutil.copy(src / "package.blood", dst)
    shutil.copy(PACKAGES.parent / "package.lock", root)
    (root / "workspace.blood").write_text(
        'Workspace { members: [".", "packages/*", "packages/ci/search"], toolchain: "0.0.30" }\n'
    )
    (root / "package.blood").write_text("""Package {
    name: "search-demo"
    caps: []
    deps: [Dep { name: "ci.search" }, Dep { name: "fs" }, Dep { name: "registry" }]
}
""")
    (root / "src").mkdir()
    # At build time, record the exact bytes compiled into this consumer.
    # Never use a discovery-time hash to grant a new handler.
    source = (root / "packages/ci/search/src/opencode/search/flow.blood").read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    assert b'"###' not in source
    fixture = f'priv const expected_digest: str = "{digest}"\npriv const source: str = r###"{source.decode()}"###\n'
    (root / "src/route_tests.blood").write_text((HERE / "route.blood.in").read_text() + "\n" + fixture)
    subprocess.run(["blood", "lint", "src"], cwd=root, check=True)
    for mode in ("--guard", "--asan"):
        subprocess.run(["blood", "--frozen", "test", "--offline", "--engine", "native", mode, "src"],
                       cwd=root, timeout=120, check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="search-demo-") as temp:
        test(Path(temp))
