"""Build a standalone consumer and compare it to a pinned synthetic app."""
from pathlib import Path
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
APP = "packages/smithers/app-core/"
PLUGIN = "packages/smithers/agent/plugin/src/"
BOUNDED = "packages/smithers/flows/canonical/src/BoundedJson.ts"
FILES = [APP + "src/" + name + ".ts" for name in (
    "index", "CauseReceipt", "Principal", "Core", "SdkAdapter", "McpAdapter", "GuiAdapter", "CliAdapter"
)]
FILES += [PLUGIN + name + ".ts" for name in ("Contribution", "internal/path", "JsonSchema", "Host")]
FILES += [APP + "test/support/fixture.ts", BOUNDED]
PACKAGES = ("app-core", "crypto", "canonical", "registry", "plugin")


def sources(base, checkout, modules):
    raw = sys.stdin.buffer.read() if checkout == "-" else subprocess.check_output(
        ["git", "-C", checkout, "archive", REV, "--", *FILES], timeout=30
    )
    if subprocess.check_output(["git", "get-tar-commit-id"], input=raw).decode().strip() != REV:
        raise ValueError("Expected the pinned Smithers archive")
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            if member.name not in FILES or not member.isfile():
                continue
            dest = base / member.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.extractfile(member).read())
    effect = (modules / "effect").resolve(strict=True)
    meta = json.loads((effect / "package.json").read_text())
    if (meta["name"], meta["version"]) != ("effect", "4.1.1"):
        raise ValueError("The oracle needs the pinned Effect 4.1.1")
    node = base / "node_modules"
    canonical = node / "@smthrs/canonical"
    canonical.mkdir(parents=True)
    (node / "effect").symlink_to(effect)
    (node / "@smthrs/plugin").symlink_to(base / PLUGIN)
    (canonical / "BoundedJson.ts").symlink_to(base / BOUNDED)
    (canonical / "index.ts").write_text('export * as BoundedJson from "./BoundedJson.ts"\n')


def main():
    test = Path(__file__).resolve().parent
    packages = test.parent.parent
    with tempfile.TemporaryDirectory(prefix="app-core-") as directory:
        base = Path(directory)
        sources(base, sys.argv[1], Path(sys.argv[2]))
        root = base / "blood"
        app = root / "packages" / "consumer"
        (app / "src").mkdir(parents=True)
        (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
        shutil.copyfile(packages.parent / "package.lock", root / "package.lock")
        for name in PACKAGES:
            package = root / "packages" / name
            shutil.copytree(packages / name / "src", package / "src")
            shutil.copyfile(packages / name / "package.blood", package / "package.blood")
        (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.main"
    caps: [.Stdio, .Random, .Clock]
    deps: [Dep { name: "app-core" }]
}
""")
        shutil.copyfile(test / "consumer.blood.in", app / "src/main.blood")
        readme = (test.parent / "README.md").read_text()
        for index, section in enumerate(readme.split("```blood\n")[1:]):
            (app / f"src/example_{index}.blood").write_text(section.split("```", 1)[0])
        binary = root / "consumer"
        subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=root, check=True, timeout=60)
        subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)],
                       cwd=root, check=True, timeout=180)
        shutil.copyfile(test / "reference.ts", base / "reference.ts")
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=base, check=True, timeout=120)


if __name__ == "__main__":
    if sys.argv[1:] == ["--files"]:
        print("\n".join(FILES))
    else:
        main()
