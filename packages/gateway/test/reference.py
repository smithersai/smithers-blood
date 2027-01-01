"""Compare an external Blood consumer to the pinned Smithers gateway offline."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
MODULES = {
    "gateway": "Diagnosis GatewayError GatewayProjection GatewaySchema GatewayServer Projections "
               "internal/callEvents internal/digestIndex internal/digestMemory internal/nativeResolution internal/nodeEvents",
    "control": "Control ControlError ControlExecutor ControlFacts ControlSchema Health JevSessionChecker Lineage Monitor",
    "flows/database": "DatabaseMetrics Dialect DurableWriter internal/CommitScope internal/WriteLock "
                      "internal/WriteRetry internal/WriteTally internal/ReadOnly internal/ReadTransaction",
    "flows/journal": "CallFact EngineEvent ExecutionFact Journal JournalEvent StepFact",
    "agent/registry": "Descriptor",
    "notifications": "Notification NotificationEvent NotificationQueue NotificationState SteerPayload "
                     "internal/foldCache internal/replay",
}
FILES = {f"packages/smithers/{pkg}/src/{name}.ts": f"{Path(pkg).name}/src/{name}.ts"
         for pkg, names in MODULES.items() for name in names.split()}
PACKAGES = ("control", "crypto", "database", "journal", "engine-store", "run-store",
            "canonical", "keys", "plan", "gateway")


def reference(base, checkout, dependencies):
    raw = sys.stdin.buffer.read() if checkout == "-" else subprocess.check_output(
        ["git", "-C", checkout, "archive", REV, "--", *FILES], timeout=30
    )
    if subprocess.check_output(["git", "get-tar-commit-id"], input=raw).decode().strip() != REV:
        raise ValueError("Expected a pinned gateway archive")
    node = base / "node_modules"
    packages = node / "@smthrs"
    packages.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            if member.name in FILES and member.isfile():
                dest = packages / FILES[member.name]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(archive.extractfile(member).read())
    for pkg, names in MODULES.items():
        root = packages / Path(pkg).name
        (root / "package.json").write_text(json.dumps({
            "name": "@smthrs/" + root.name, "type": "module",
            "exports": {".": "./index.ts", "./*": "./src/*.ts"}
        }))
        (root / "index.ts").write_text("".join(
            f'export * as {name} from "./src/{name}.ts"\n'
            for name in names.split() if "/" not in name
        ))
    effect = (dependencies / "effect").resolve(strict=True)
    if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
        raise ValueError("Expected Effect 4.1.1")
    (node / "effect").symlink_to(effect)
    for name in ("canonical", "capability", "core", "crypto", "flow", "keys", "plan"):
        (packages / name).symlink_to((dependencies / "@smthrs" / name).resolve(strict=True))
    # Evaluate the exact handler body with a synthetic authenticated principal
    # and recording Control port, without importing any server or transport.
    server = (packages / "gateway/src/GatewayServer.ts").read_text()
    start = server.index('Effect.gen(function*() {', server.index('"Approval.Submit":'))
    end = server.index('), Effect.tapCause(ControlServer.logDefect)),', start)
    (base / "submit.ts").write_text(
        'import { Effect } from "effect"\n'
        'import * as ControlError from "@smthrs/control/ControlError"\n'
        'import * as ControlExecutor from "@smthrs/control/ControlExecutor"\n'
        'export const submit = (input, ControlPrincipal, control) => ' + server[start:end + 1] + '\n'
    )


def main():
    test = Path(__file__).resolve().parent
    packages = test.parent.parent
    with tempfile.TemporaryDirectory(prefix="gateway-") as directory:
        base = Path(directory)
        reference(base, sys.argv[1], Path(sys.argv[2]))
        shutil.copyfile(test / "reference.ts", base / "reference.ts")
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
    caps: [.Stdio]
    deps: [Dep { name: "gateway" }]
}
""")
        shutil.copyfile(test / "consumer.blood.in", app / "src/main.blood")
        readme = (test.parent / "README.md").read_text()
        snippets = [section.split("```", 1)[0] for section in readme.split("```blood\n")[1:]]
        namespace = "namespace gateway_example;\n"
        if len(snippets) != 3 or not all(item.startswith(namespace) for item in snippets):
            raise ValueError("Expected the three gateway_example snippets")
        (app / "src/example.blood").write_text(
            namespace + "".join(item.removeprefix(namespace) for item in snippets)
        )
        binary = root / "consumer"
        subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=root, check=True, timeout=60)
        subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)],
                       cwd=root, check=True, timeout=180)
        subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", str(binary)],
                       cwd=base, check=True, timeout=120)


if __name__ == "__main__":
    if sys.argv[1:] == ["--files"]:
        print("\n".join(FILES))
    else:
        main()
