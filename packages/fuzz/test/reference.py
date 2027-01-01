"""Check a standalone Blood unit-test consumer against the pinned Smithers Fuzz API."""

import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
FILES = [
    f"packages/fuzz/src/{module}.ts"
    for module in ("Fuzz", "internal/arbitrary/model", "internal/fuzz/engine",
                   "internal/fuzz/tape", "internal/fuzz/format")
]


def reference(root, checkout, modules):
    archive = sys.stdin.buffer.read() if checkout == "-" else subprocess.check_output(
        ["git", "-C", checkout, "archive", REV, "--", *FILES], timeout=30
    )
    if subprocess.check_output(["git", "get-tar-commit-id"], input=archive).decode().strip() != REV:
        raise ValueError("Expected a pinned Smithers archive")
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        for name in FILES:
            member = source.getmember(name)
            if not member.isfile():
                raise ValueError("Expected a source file")
            destination = root / name.removeprefix("packages/fuzz/")
            destination.parent.mkdir(exist_ok=True, parents=True)
            destination.write_bytes(source.extractfile(member).read())
    effect = (modules / "effect").resolve(strict=True)
    if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
        raise ValueError("Expected Effect 4.1.1")
    (root / "node_modules").mkdir()
    (root / "node_modules/effect").symlink_to(effect)


def build(test, root):
    app = root / "packages/consumer"
    (app / "src").mkdir(parents=True)
    (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    package = root / "packages/fuzz"
    shutil.copytree(test.parent / "src", package / "src")
    shutil.copyfile(test.parent / "package.blood", package / "package.blood")
    (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.main"
    caps: [.Stdio]
    deps: [Dep { name: "fuzz" }]
}
""")
    shutil.copyfile(test / "consumer.blood.in", app / "src/main.blood")
    readme = (test.parent / "README.md").read_text()
    for index, section in enumerate(readme.split("```blood\n")[1:]):
        (app / f"src/example_{index}.blood").write_text(section.split("```", 1)[0])
    binary = root / "consumer"
    subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=root, check=True, timeout=90)
    subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)],
                   cwd=root, check=True, timeout=120)
    return binary


def main():
    test = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="property-") as temporary:
        root = Path(temporary)
        reference(root, sys.argv[1], Path(sys.argv[2]))
        shutil.copyfile(test / "reference.ts", root / "reference.ts")
        binary = build(test, root)
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=root, check=True, timeout=180)


if __name__ == "__main__":
    if sys.argv[1:] == ["--files"]:
        print("\n".join(FILES))
    else:
        main()
