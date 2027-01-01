"""Offline Stage 7 digest oracle and optional synthetic history growth probe.

  python3 packages/ci/chain/test/frame_reference.py /path/to/draft/src/chain
  python3 packages/ci/chain/test/frame_reference.py --benchmark
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
# Smithers 1737ced2cff41827520e37a5a20c4cef7bb518ce, packages/ci/src/chain.
# Only the digest functions are executed. Pin the exact bytes independently
# of all schema imports and the local provider and application packages.
EXCERPTS = {
    "Math.ts": ([(23, 219), (284, 293)], "e30dd4ab05150f0fedd69183874793ce7254680add537094cc45aa6a8296e42c"),
    "ModelState.ts": ([(471, 535)], "19e93f81bcdeeec93ca560f678f99862ba141bdca91d90c66786c04500929389"),
}


def excerpt(root, name):
    ranges, expected = EXCERPTS[name]
    raw = (root / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        lines = raw.splitlines(keepends=True)
        raw = b"".join(b"".join(lines[lo-1:hi]) for lo, hi in ranges)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"unexpected draft digest functions in {name}")
    return raw


def build(work, release):
    (work / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    ci = HERE.parent.parent
    packages = ci.parent
    for source in (HERE.parent, ci / "api", ci / "factory", packages / "canonical", packages / "targets", packages / "errors"):
        target = work / "packages" / source.name
        shutil.copytree(source / "src", target / "src", ignore=shutil.ignore_patterns("*tests.blood"))
        shutil.copyfile(source / "package.blood", target / "package.blood")
    app = work / "packages/consumer"
    (app / "src").mkdir(parents=True)
    (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.main"
    caps: [.Stdio]
    deps: [Dep { name: "ci.chain" }, Dep { name: "ci.factory" }]
}
""")
    for module in ("frame_consumer", "frame_benchmark"):
        shutil.copyfile(HERE / f"{module}.blood.in", app / f"src/{module}.blood")
    docs = (HERE.parent / "FRAMES.md").read_text()
    example = docs.split("```blood\n", 1)[1].split("\n```", 1)[0]
    (app / "src/example.blood").write_text(example + "\n")
    binary = work / "frames"
    subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=work, check=True, timeout=120)
    subprocess.run(["blood", "build", "consumer.main", "--release" if release else "--dev", "-o", str(binary)],
                   cwd=work, check=True, timeout=300)
    return binary


def verify_ownership(work):
    # Negative checks stay outside the library and the positive app build.
    probe = work / "packages/consumer/src/negative.blood"
    probe.write_text("""namespace outside;

pub fn write_stamp(mut line: ci.chain.derive.Line) {
    line.stamp = "external"
}

pub fn write_state(mut line: ci.chain.derive.Line) {
    line.state.epoch += 1
}

priv fn edit(mut state: ci.chain.core.State) { state.epoch += 1 }

pub fn write_view(line: ci.chain.derive.Line) {
    let borrowed = line.state()
    edit(mut borrowed)
}

pub fn decode_index(text: str) -> ci.chain.derive.Line fails { std.json.Bad } {
    std.json.decode<ci.chain.derive.Line>(text)?
}
""")
    result = subprocess.run(["blood", "check", "--all-errors", str(probe.relative_to(work))], cwd=work,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    probe.unlink()
    expected = ("sealed_field_write: stamp", "sealed_field_write: state",
                "found `view ci.chain.core.State`", "no impl of `std.Json` for `ci.chain.derive.Line`")
    if result.returncode == 0 or not all(token in result.stdout for token in expected):
        raise AssertionError(result.stdout)
    print("External package cannot write the stamp or state, mutate its view, or deserialize an index")


def compare(work, binary, source, policy):
    (work / "Math.ts").write_bytes(excerpt(source, "Math.ts"))
    (work / "ModelState.ts").write_bytes(b'import { canonicalDigest } from "./Math.ts"\n' + excerpt(source, "ModelState.ts"))
    shutil.copyfile(HERE / "frame_reference.ts", work / "reference.ts")
    data = subprocess.check_output([binary], cwd=work, input=b"vectors-policy" if policy else b"vectors", timeout=90)
    subprocess.run(["bun", "--no-install", "--no-env-file", "reference.ts", "policy" if policy else "legacy"],
                   input=data, cwd=work, check=True, timeout=30)


def measure(work, binary, policy):
    samples = json.loads(subprocess.check_output([binary], cwd=work, input=b"benchmark-policy" if policy else b"benchmark", timeout=480))
    if [row["depth"] for row in samples] != [20, 100]:
        raise ValueError("expected shallow and deep tips")
    for row in samples:
        if row["positives"] < 30 or len(row["resident_ns"]) != 9 or len(row["legacy_ns"]) != 3:
            raise ValueError("missing samples or insufficient training")
        for values in (row["resident_ns"], row["legacy_ns"]):
            if min(values) <= 0:
                raise ValueError("invalid timer reading")
        print(json.dumps(row, separators=(",", ":")))
        old = statistics.median(row["legacy_ns"]) / 1e6
        new = statistics.median(row["resident_ns"]) / 1e6
        print(f"depth {row['depth']} median resident {new:.2f} ms, legacy {old:.2f} ms, speedup {old/new:.2f}x")
    shallow, deep = [statistics.median(row["resident_ns"]) for row in samples]
    ratio = deep / shallow
    outcome = "met" if ratio <= 1.5 else "missed"
    print(f"deep / shallow median {ratio:.3f}x, P41 growth threshold <= 1.5x {outcome}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path, nargs="?")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--policy", action="store_true", help="require the Stage 7 public line policy")
    args = parser.parse_args()
    if not args.draft and not args.benchmark:
        parser.error("provide the draft chain path or --benchmark")
    with tempfile.TemporaryDirectory(prefix="stage7-frames-") as tmp:
        work = Path(tmp)
        binary = build(work, args.benchmark)
        verify_ownership(work)
        if args.draft:
            compare(work, binary, args.draft, False)
            if args.policy:
                compare(work, binary, args.draft, True)
        if args.benchmark:
            measure(work, binary, args.policy)


if __name__ == "__main__":
    main()
