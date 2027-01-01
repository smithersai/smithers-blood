"""Compare inert replay diagnostics to two pinned pure Smithers modules.

Run from this checkout with preinstalled Blood 0.0.30, Bun and Effect 4.1.1.
Pass a directory holding the unmodified Failures.ts and Secrets.vibe files
from the pinned revision, and the installed Effect package directory.
The runner executes no transcript, reads no logs, and retrieves no packages.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CI = HERE.parent.parent
PIN = "849c604f750f9d56f5b8d862c634114224b22582"
SHA = {
    "Failures.ts": "9c1da7ea1d1b01fe04ca2265680029b83ea6cbc421c6a24ec487b6cb393888d3",
    "Secrets.vibe": "2482e1854a24d5c9658e37c1133b71dc33f8d9d1aa9c207ace0207f05959506b",
}


def checked(source: Path, name: str) -> str:
    data = (source / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA[name]:
        raise ValueError(f"expected {name} at Smithers {PIN}")
    return data.decode()


def oracle(work: Path, source: Path, effect: Path):
    # Only the pinned constant is needed from Inventory.vibe. Avoid loading
    # the inventory, package runner, process spawner or any project hooks.
    code = checked(source, "Failures.ts")
    code = "\n".join(line for line in code.splitlines() if not line.startswith("import type "))
    code = code.replace('import { runnerEntry } from "../contract/Inventory.vibe"',
                        'const runnerEntry = "__smithers_ci_step"')
    code = code.replace('"../inventory/Secrets.vibe"', '"./Secrets.ts"')
    (work / "Failures.ts").write_text(code)
    (work / "Secrets.ts").write_text(checked(source, "Secrets.vibe"))
    if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
        raise ValueError("expected Effect 4.1.1")
    (work / "node_modules").mkdir()
    (work / "node_modules/effect").symlink_to(effect.resolve(strict=True), target_is_directory=True)
    shutil.copyfile(HERE / "vectors.ts", work / "vectors.ts")
    output = subprocess.check_output(
        ["bun", "--no-install", "--no-env-file", "vectors.ts"], cwd=work, timeout=30)
    return json.loads(output)


def build(work: Path) -> Path:
    # Compile a separate caller to prove that every referenced function is
    # public and that the diagnostic library itself needs zero capabilities.
    (work / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    for original in (CI / "chain", CI.parent / "canonical", CI.parent / "targets"):
        target = work / "packages" / original.name
        shutil.copytree(original / "src", target / "src", ignore=shutil.ignore_patterns("*tests.blood"))
        shutil.copyfile(original / "package.blood", target / "package.blood")
    lib = work / "packages/replay"
    shutil.copytree(CI / "src/replay", lib / "src/replay", ignore=shutil.ignore_patterns("*tests.blood"))
    shutil.copyfile(CI / "src/text.blood", lib / "src/text.blood")
    (lib / "package.blood").write_text('Package {\n name: "replay"\n caps: []\n deps: [Dep { name: "ci.chain" }]\n}\n')
    main = work / "packages/consumer"
    (main / "src").mkdir(parents=True)
    (main / "package.blood").write_text(
        'Package {\n name: "consumer"\n entry: "consumer.main"\n caps: [.Stdio]\n deps: [Dep { name: "replay" }, Dep { name: "ci.chain" }]\n}\n')
    shutil.copyfile(HERE / "consumer.blood.in", main / "src/main.blood")
    example = (CI / "REPLAY.md").read_text().split("```blood\n", 1)[1].split("\n```", 1)[0]
    (main / "src/example.blood").write_text(example + "\n")
    binary = work / "compare"
    subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=work, check=True, timeout=120)
    subprocess.run(["blood", "build", "consumer.main", "--dev", "-o", str(binary)], cwd=work, check=True, timeout=240)
    return binary


def compare(binary: Path, batch) -> int:
    fixture = json.dumps(batch["input"], ensure_ascii=False, separators=(",", ":")).encode()
    got = json.loads(subprocess.check_output([binary], input=fixture, timeout=45))
    want = batch["expected"]
    if got.keys() != want.keys():
        raise ValueError("incomplete comparison")
    errors = []
    total = 0
    for key, values in want.items():
        actual = got[key]
        if len(actual) != len(values):
            raise ValueError(f"wrong number of {key} rows")
        for index, value in enumerate(values):
            if actual[index] != value:
                errors.append(f"{key}[{index}]")
        total += len(values)
    if errors:
        # Never reproduce input bodies on stdout or stderr.
        raise ValueError(f"{len(errors)}/{total} differences at " + ", ".join(errors[:24]))
    return total


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: reference.py PINNED_SOURCE_DIR EFFECT_DIR")
    with tempfile.TemporaryDirectory(prefix="replay-diagnostics-") as tmp:
        work = Path(tmp)
        batches = oracle(work, Path(sys.argv[1]), Path(sys.argv[2]))
        binary = build(work)
        for batch in batches:
            count = compare(binary, batch)
            print(f"{batch['name']} matched {count} projections")


if __name__ == "__main__":
    main()
