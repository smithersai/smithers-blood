"""Offline differential against the upstream TypeScript simulator and Lean receipts."""
from hashlib import sha256
from pathlib import Path
from subprocess import PIPE, run
from tempfile import TemporaryDirectory
import json
import shutil
import sys


PACKAGE = Path(__file__).resolve().parents[1]
REF = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
SOURCE = "packages/smithers/app-state"
GENERATOR = "f6bc6234786422d41af87d2e73f1fb939d180f20125939b03ea025abd723ebfd"


def stage(root):
    (root / "workspace.blood").write_text('Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n')
    (root / "package.blood").write_text(
        'Package { name: "trace", caps: [.Stdio], entry: "app_oracle.main", '
        'deps: [Dep { name: "app-state" }, Dep { name: "canonical" }] }\n'
    )
    for package in (PACKAGE, PACKAGE.parent / "canonical"):
        target = root / "packages" / package.name
        shutil.copytree(package / "src", target / "src")
        shutil.copyfile(package / "package.blood", target / "package.blood")
    (root / "src").mkdir()
    shutil.copyfile(PACKAGE / "test/trace.blood.in", root / "src/main.blood")
    run(["blood", "check", "--offline", "--all-errors", "src"], cwd=root, check=True, timeout=90)
    run(["blood", "lint", "--offline", "src"], cwd=root, check=True, timeout=90)
    run(["blood", "build", "--offline", "-o", "trace"], cwd=root, check=True, timeout=180)


def oracle(root, repository, effect):
    if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
        raise ValueError("Use the existing installation of effect 4.1.1")
    archive = sys.stdin.buffer.read() if repository == "-" else run(
        ["git", "-C", repository, "archive", REF, SOURCE], check=True, capture_output=True
    ).stdout
    ref = run(["git", "get-tar-commit-id"], check=True, input=archive, capture_output=True).stdout.decode().strip()
    if ref != REF:
        raise ValueError("Expected the pinned Smithers revision")
    run(["tar", "-xf", "-"], cwd=root, input=archive, check=True)
    app = root / SOURCE
    (app / "node_modules").mkdir()
    (app / "node_modules/effect").symlink_to(effect, target_is_directory=True)
    tests = app / "test"
    source = (tests / "DifferentialFuzz.test.ts").read_bytes()
    if sha256(source).hexdigest() != GENERATOR:
        raise ValueError("Simulator differs from the pinned generator")
    # Retain its generation code and invariant checks. Omit only the Vitest
    # import, optional trace-file writer and test registration.
    code = source.decode().split("const writeTo = process.env", 1)[0]
    code = code.replace('import { describe, expect, it } from "vitest"', "")
    (tests / "generated.ts").write_text(code + "\nexport { traces }\n")
    shutil.copyfile(PACKAGE / "test/reference.ts", tests / "reference.ts")
    shutil.copyfile(PACKAGE / "test/edges.ts", tests / "edges.ts")
    cases = run(["bun", "--no-install", "test/edges.ts"], cwd=app, check=True, stdout=PIPE, timeout=90)
    check_edges(root.parent, [json.loads(line) for line in cases.stdout.splitlines()])
    output = run(["bun", "--no-install", "test/reference.ts"], cwd=app, check=True, stdout=PIPE, timeout=180)
    return [json.loads(line) for line in output.stdout.splitlines()]


def check_edges(root, cases):
    if len(cases) != 807:
        raise ValueError("Missing schema or pin checks")
    for index in range(0, len(cases), 20):
        batch = cases[index:index + 20]
        data = "".join(line + "\n" for line, _ in batch).encode()
        output = run([root / "trace"], input=data, stdout=PIPE, check=True, timeout=60).stdout.splitlines()
        if len(output) != len(batch):
            raise ValueError("Missing decoder results")
        for (raw, expected), actual in zip(batch, output):
            if json.loads(actual) != expected:
                raise AssertionError(f"Wire mismatch {raw[:180]} -> {actual[:180]} vs {str(expected)[:180]}")
    print(f"Matched {len(cases) - 1} Effect schema projections and a 192-command pin history.")


def compare(root, traces):
    if len(traces) != 500:
        raise ValueError("Missing seeded traces")
    total = 0
    for index in range(0, len(traces), 20):
        batch = traces[index:index + 20]
        data = "".join(line + "\n" for line, _ in batch).encode()
        completed = run([root / "trace"], input=data, stdout=PIPE, check=True, timeout=60)
        output = completed.stdout.splitlines()
        if len(output) != len(batch):
            raise ValueError("Missing Blood output")
        for (_, expected), raw in zip(batch, output):
            actual = json.loads(raw)
            seed = expected["seed"]
            for name in ("results", "stateHashes"):
                for i, (left, right) in enumerate(zip(expected[name], actual[name])):
                    if left != right:
                        raise AssertionError(f"Seed {seed}, op {i}, {name}: {left} != {right}")
            if actual != expected:
                raise AssertionError(f"Seed {seed} has a different world or receipt")
            total += expected["ops"]
    if total != 36825:
        raise ValueError("Unexpected operation count")
    print(f"Matched {len(traces)} TypeScript traces and Lean receipts, {total} operation codes and state hashes.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: reference.py SMITHERS_REPO EFFECT_DIR")
    with TemporaryDirectory(prefix="app-state-") as tmp:
        root = Path(tmp)
        stage(root)
        checkout = root / "reference"
        checkout.mkdir()
        compare(root, oracle(checkout, sys.argv[1], Path(sys.argv[2]).resolve()))
