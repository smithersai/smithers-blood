"""Offline differential and isolated consumer for the replay timing report."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

TEST = Path(__file__).resolve().parent
PACKAGES = TEST.parents[2]
PIN = "fa42f71a4e2a2c9ae5f4109a9b75b0f09587db9c"
HASHES = {
    "packages/ci/src/contract/ReplayReport.vibe": "6a5af4042a0e5c5c13cf24fc8a0f55d43f25942f4aca3983c78c9abcc463ccfd",
    "packages/ci/src/contract/Inventory.vibe": "40358d3d6a2aee1da97b4998acb6c22a906f6c65dd6df1741e279c0a1cd7575a",
    "packages/ci/src/contract/RunRecord.vibe": "7c0608dc63474c4c04939c58d8d85d425deb6529e847214e124a20f991c17aa4",
    "packages/ci/src/contract/Selection.vibe": "749ee61f9268967e8e693e9b08f2a9fe2de90b620bfbc836123a4acc65b1e381",
    "packages/ci/src/report/Timing.ts": "2e33e9e43a89596c2a0b1e96e5e805338b4f4599eb1ec3b19305e8451c7af4fd",
    "packages/ci/src/report/Format.vibe": "a3392de9abbe53a5b58b3a8bc315d8a6c9fb8ada426412d08d4bea85354dd4d2",
    "packages/smithers/build/targets/src/Execution.ts": "72bb8ad57ca994e5bbc531b2244d28df1256cae1b5014652ae6be6e6a0ae946e",
    "packages/ci/test/fixtures/replay-report.example.json": "db540c85288a3fec8c4e846ac8814f50b7dacaabd7623315dc28bd23312eef45",
}


def sources(checkout):
    bundle = json.load(sys.stdin) if checkout == "-" else {
        path: subprocess.check_output(["git", "-C", checkout, "show", f"{PIN}:{path}"], timeout=30).decode()
        for path in HASHES
    }
    for path, digest in HASHES.items():
        if hashlib.sha256(bundle[path].encode()).hexdigest() != digest:
            raise ValueError(f"Unrecognized source for {path} at {PIN}")
    return {path: bundle[path] for path in HASHES}


def install_oracle(root, bundle, modules):
    # Import no replay, inventory, scheduler, rendering, process or disk code.
    # These .vibe files are TypeScript. Keep only the actual pure declarations
    # used by Timing.ts, preserving the ReplayReport schema and both accessors.
    src = {Path(path).stem: text for path, text in bundle.items()}

    def declaration(module, name):
        text = src[module]
        start = re.search(rf"^(?:export )?const {name}\b", text, re.M).start()
        return text[start:text.index("\n\n", start)] + "\n"

    imports = ['import * as Schema from "effect/Schema"\n']
    for module, names in (
        ("Inventory", ["Unsupported", "NotReplayed", "ToolVersion"]),
        ("RunRecord", ["Mode", "Verdict"]),
        ("Execution", ["Parts", "Recorder", "StatusCounts"]),
        ("Selection", ["Metrics"]),
    ):
        imports.extend(declaration(module, name) for name in names)
    contract = src["ReplayReport"]
    cut = contract.index("/**", contract.index("const elapsed ="))
    decls = contract[contract.index("const count ="):cut]
    (root / "contract").mkdir()
    (root / "report").mkdir()
    (root / "contract/ReplayReport.ts").write_text(imports[0] + decls + "\n".join(imports[1:]) + contract[cut:])
    helpers = ["duration", "pad", "times", "ratio", "count", "normalDiffers", "speedupCommits", "jobsCovered"]
    (root / "report/Format.ts").write_text("\n".join(declaration("Format", name) for name in helpers))
    (root / "report/Timing.ts").write_text(src["Timing"].replace('.vibe"', '.ts"'))
    (root / "example.json").write_text(src["replay-report.example"])
    for path in ["timing_reuse.json", "timing_partial.json", "timing_reference.ts"]:
        shutil.copyfile(TEST / path, root / path)
    effect = (Path(modules) / "effect").resolve(strict=True)
    if json.loads((effect / "package.json").read_text())["version"] != "4.1.1":
        raise ValueError("Expected an installed Effect 4.1.1")
    (root / "node_modules").mkdir()
    (root / "node_modules/effect").symlink_to(effect)


def blood(root, *args):
    subprocess.run(["blood", *args], cwd=root, check=True, timeout=240, stdout=sys.stderr)


def workspace(root, examples):
    (root / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    for name in ("ci/report", "canonical", "ui", "ui-css", "ui-styleguide"):
        source = PACKAGES / name
        destination = root / "packages" / source.name
        shutil.copytree(source / "src", destination / "src")
        shutil.copyfile(source / "package.blood", destination / "package.blood")
    consumer = root / "packages/consumer"
    (consumer / "src").mkdir(parents=True)
    config = "" if examples else 'entry: "consumer.main",'
    caps = "[]" if examples else "[.Stdio]"
    (consumer / "package.blood").write_text(
        f'Package {{ name: "consumer", {config} caps: {caps}, deps: [Dep {{ name: "ci.report" }}] }}\n'
    )
    if examples:
        sections = (TEST.parent / "TIMING.md").read_text().split("```blood\n")[1:]
        if not sections:
            raise ValueError("Missing consumer examples")
        for i, section in enumerate(sections):
            (consumer / "src" / f"example_{i}.blood").write_text(section.split("```", 1)[0])
        blood(root, "lint", "packages/consumer/src")
        for mode in ("--guard", "--asan"):
            blood(root, "test", "--offline", mode, "--engine", "native", "packages/consumer/src")
    else:
        shutil.copyfile(TEST / "timing_consumer.blood.in", consumer / "src/main.blood")
        blood(root, "lint", "packages/consumer/src")
        blood(root, "build", "--offline", "consumer.main", "--dev", "-o", str(root / "consumer"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", action="store_true", help="emit the checked source bundle, for a separate build host")
    parser.add_argument("--consumer", action="store_true", help="run the zero-capability examples without TypeScript")
    parser.add_argument("checkout", nargs="?", help="Smithers Git checkout, or - for a checked bundle on stdin")
    parser.add_argument("modules", nargs="?", help="node_modules containing Effect 4.1.1")
    args = parser.parse_args()
    if args.extract and args.checkout:
        json.dump(sources(args.checkout), sys.stdout)
        return
    if not args.consumer and not (args.checkout and args.modules):
        parser.error("expected --consumer or a Smithers checkout and installed modules")
    with tempfile.TemporaryDirectory(prefix="timing-") as directory:
        root = Path(directory)
        if not args.consumer:
            install_oracle(root, sources(args.checkout), args.modules)
        workspace(root, args.consumer)
        if not args.consumer:
            subprocess.run(["bun", "--no-install", "--no-env-file", "timing_reference.ts", str(root / "consumer")],
                           check=True, cwd=root, timeout=180)


if __name__ == "__main__":
    main()
