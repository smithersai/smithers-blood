"""Build a fresh Blood consumer and compare it to the pinned Smithers FS source."""
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REVISION = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
FLOW_PACKAGES = ("core", "flow", "canonical", "capability", "plan", "crypto", "keys")
FS = "packages/smithers/agent/fs"
REGISTRY = "packages/smithers/agent/registry"
CASES = ("number", "boolean", "number-to-number-text", "number-text-to-number", "void")
DEPENDENCIES = {
    "@types/node": "26.6.12", "@babel/parser": "7.29.20", "@clack/prompts": "1.9.0",
    "effect": "4.1.1", "yaml": "2.9.1", "incur": "0.5.1", "vibelang": "0.0.13",
    "vibelang-runtime": "0.0.16",
}
ROUTER = ("fs", "registry", "canonical", "plan")
BLOOD = (*ROUTER, "fs/directive", "core", "flows", "platform-bun",
    "platform-node", "flow", "capability", "crypto", "keys", "engine",
    "engine-store", "database", "run-store", "journal",
)


def source(repo: str, dest: Path, deps: Path) -> None:
    packages = [FS, REGISTRY] + ["packages/smithers/flows/" + name for name in FLOW_PACKAGES]
    files = [folder + "/" + leaf for folder in packages for leaf in ("package.json", "src")]
    files += [FS + "/tsconfig.json", REGISTRY + "/test/support/VirtualFileSystem.ts",
              FS + "/test/fixtures/router/flows", FS + "/test/fixtures/command/visible.ts",
              FS + "/test/fixtures/command/deploy.ts"]
    files += [FS + "/test/fixtures/scalar/" + name + ".ts" for name in CASES]
    build_cli = "packages/smithers/build/build-cli"
    files += [build_cli + "/package.json", "packages/smithers/flows/journal/package.json",
              "packages/smithers/flows/journal/src/Redaction.ts"]
    files += [build_cli + "/src/" + name + ".ts" for name in (
        "Positionals", "Reporter", "Ansi", "Environment", "OutputStream", "internal/FailedTestFiles"
    )]
    # A trusted runner may stream the same git archive on stdin.
    archive = sys.stdin.buffer.read() if repo == "-" else subprocess.check_output(
        ["git", "-C", repo, "archive", REVISION, "--", *files], timeout=30
    )
    commit = subprocess.check_output(["git", "get-tar-commit-id"], input=archive).decode().strip()
    if commit != REVISION:
        raise ValueError("expected the pinned Smithers archive")
    with tarfile.open(fileobj=io.BytesIO(archive)) as entries:
        for item in entries:
            if not item.isfile() or not any(item.name == path or item.name.startswith(path + "/") for path in files):
                continue
            parts = Path(item.name).parts
            if ".." in parts or "node_modules" in parts:
                raise ValueError(item.name)
            target = dest.joinpath(*parts[3:])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(entries.extractfile(item).read())
    modules = dest / "node_modules"
    (modules / "@smthrs").mkdir(parents=True)
    for name in (*FLOW_PACKAGES, "registry", "build-cli", "journal"):
        (modules / "@smthrs" / name).symlink_to(dest / name)
    for name, version in DEPENDENCIES.items():
        target = (deps / name).resolve(strict=True)
        manifest = json.loads((target / "package.json").read_text())
        if (manifest["name"], manifest["version"]) != (name, version):
            raise ValueError(f"expected {name} {version}")
        path = modules / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)


def main() -> None:
    if len(sys.argv) not in (1, 3):
        raise SystemExit("usage: consumer.py [SMITHERS_REPO TRUSTED_NODE_MODULES]")
    differential = len(sys.argv) == 3
    suite = Path(__file__).resolve().parent
    packages = suite.parent.parent
    with tempfile.TemporaryDirectory(prefix="fs-consumer-") as scratch:
        base = Path(scratch)
        root = base / "consumer"
        app = root / "packages" / "fs-consumer"
        (app / "src").mkdir(parents=True)
        members = '["packages/*", "packages/fs/directive"]' if differential else '["packages/*"]'
        (root / "workspace.blood").write_text('Workspace { members: ' + members + ', toolchain: "0.0.30" }\n')
        shutil.copyfile(packages.parent / "package.lock", root / "package.lock")
        for name in (BLOOD if differential else ROUTER):
            dest = root / "packages" / name
            shutil.copytree(packages / name / "src", dest / "src")
            shutil.copyfile(packages / name / "package.blood", dest / "package.blood")
        readme = (suite.parent / "README.md").read_text()
        example = readme.split("```blood\n", 1)[1].split("```", 1)[0]
        if not differential:
            (app / "package.blood").write_text('Package { name: "fs-consumer", caps: [], '
                                               'deps: [Dep { name: "fs" }, Dep { name: "registry" }] }\n')
            (app / "src/example.blood").write_text(example + '\ntest "routing guide" { assert demo()? }\n')
            for flag in ("--guard", "--asan"):
                subprocess.run(["blood", "test", "--offline", flag, "--engine", "native", "packages/fs-consumer/src"],
                               cwd=root, check=True, timeout=120)
            return
        (app / "package.blood").write_text("""Package {
    name: "fs-consumer"
    entry: "fs_consumer.main"
    caps: [.Stdio]
    deps: [Dep { name: "fs" }, Dep { name: "registry" }, Dep { name: "fs.directive" }]
}
""")
        shutil.copyfile(suite / "consumer.blood.in", app / "src" / "main.blood")
        (app / "src" / "example.blood").write_text(example)
        binary = root / "consumer"
        subprocess.run(["blood", "lint", "packages/fs-consumer/src"], cwd=root, check=True, timeout=60)
        subprocess.run(["blood", "build", "fs_consumer.main", "--dev", "-o", str(binary)],
                       cwd=root, check=True, timeout=120)
        reference = base / "reference"
        source(sys.argv[1], reference, Path(sys.argv[2]))
        shutil.copyfile(suite / "reference.ts", reference / "reference.ts")
        subprocess.run(["bun", "--no-install", "--no-env-file", "--preload", "vibelang/bun",
                        "reference.ts", str(binary)], cwd=reference, check=True, timeout=120)


if __name__ == "__main__":
    main()
