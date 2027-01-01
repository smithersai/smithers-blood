"""Reproduce Smithers Stage 7 P41 resident-scoring and visible-projection gates.

Run from an installed Blood 0.0.30 workspace, with one serial native worker.
    python3 packages/ci/chain/test/frame_latency.py
    python3 packages/ci/chain/test/frame_latency.py --reference /path/to/smithers/packages/ci --samples

The optional reference directory supplies only three pinned, offline excerpts
at 1737ced2cff41827520e37a5a20c4cef7bb518ce. With or without that directory,
the independently computed reference digest is mandatory. No host, provider,
repo, command scheduler, storage, timing-report or first-attach path is timed.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = {
    "src/chain/Math.ts": ([(23, 219), (284, 293), (320, 337), (358, 397)],
                          "288d20eb39b96e32816ac95b22607f6725780ab7301bdf1e518e894cca019e47"),
    "src/chain/Classifier.ts": ([(23, 31), (42, 545)],
                                "a70ff71b6c08e9de6adc76fddfdf1597784c61255b2b68df6be6d91735579d9b"),
    "test/stage7/Latency.test.ts": ([(38, 40), (54, 69), (72, 98)],
                                    "f7acfd03ad17141ceb913cebcfa310371ef58925a47eb42d9dcb9bf26776fd94"),
}
# Ordered [oid, mode, touched, feature digest, canonical scores digest,
# selected count, failed count] rows. Includes all 20 teacher updates.
EXPECTED = "2eff1d551d71889cdb960542337ea95672db2c174b67797eba52dd566ef58017"
MODES = ("prioritize-only", "candidate", "baseline")


def reference(root, work):
    for path, (ranges, digest) in SOURCE.items():
        raw = (root / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            lines = raw.splitlines(keepends=True)
            raw = b"".join(b"".join(lines[first-1:last]) for first, last in ranges)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"unexpected upstream excerpt in {path}")
        if path.endswith("Latency.test.ts"):
            raw = (b'import { HOST_FEATURE_COUNT } from "./Classifier.ts"\n' + raw
                   + b'\nexport { changesOf, MODES, SCORED, targetIds, WARMUPS }\n')
            (work / "generator.ts").write_bytes(raw)
        else:
            (work / Path(path).name).write_bytes(raw)
    shutil.copyfile(HERE / "frame_latency_oracle.ts", work / "oracle.ts")
    got = subprocess.check_output(["bun", "--no-install", "--no-env-file", "oracle.ts"],
                                  cwd=work, text=True, timeout=120).strip()
    if got != EXPECTED:
        raise ValueError(f"TypeScript score identity mismatch {got}")
    print(f"TypeScript reference verified {got}", flush=True)


def build(work):
    (work / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    ci = HERE.parent.parent
    shared = ci.parent
    for source in (HERE.parent, ci / "api", ci / "factory", shared / "canonical", shared / "targets", shared / "errors"):
        target = work / "packages" / source.name
        shutil.copytree(source / "src", target / "src", ignore=shutil.ignore_patterns("*tests.blood"))
        shutil.copyfile(source / "package.blood", target / "package.blood")
    app = work / "packages/consumer"
    (app / "src").mkdir(parents=True)
    (app / "package.blood").write_text("""Package {
    name: "consumer"
    entry: "consumer.latency.main"
    caps: [.Stdio]
    deps: [Dep { name: "ci.chain" }, Dep { name: "ci.factory" }]
}
""")
    for module in ("frame_consumer", "frame_benchmark", "frame_latency"):
        shutil.copyfile(HERE / f"{module}.blood.in", app / f"src/{module}.blood")
    docs = (HERE.parent / "FRAMES.md").read_text()
    example = docs.split("```blood\n", 1)[1].split("\n```", 1)[0]
    (app / "src/example.blood").write_text(example + "\n")
    (app / "src/main.blood").write_text("""namespace consumer.latency;

pub fn main() -> u8 needs { std.sys.Stdio } { consumer.latency_main() }
""")
    binary = work / "latency"
    subprocess.run(["blood", "lint", "packages/consumer/src"], cwd=work, check=True, timeout=120)
    subprocess.run(["blood", "build", "consumer.latency.main", "--release", "-o", str(binary)],
                   cwd=work, check=True, timeout=300)
    return binary


def summarize(label, times, bound_ms):
    if len(times) != 1000 or any(type(ns) is not int or ns <= 0 for ns in times):
        raise ValueError(f"{label} requires exactly 1,000 positive integer durations")
    ordered = sorted(times)
    median, p95, peak = ordered[499], ordered[949], ordered[-1]  # nearest rank, like P41
    ok = p95 <= bound_ms * 1_000_000
    print(f"{label} n=1000 p50={median/1e6:.6f} ms p95={p95/1e6:.6f} ms max={peak/1e6:.6f} ms "
          f"p95 <= {bound_ms} ms {'met' if ok else 'missed'}")
    return ok


def verify(result, show_samples):
    if len(result["warm"]) != 20 or result["positives"] != 39 or len(result["scored"]) != 1000:
        raise ValueError("incomplete warmup, training or measurements")
    if (result["final_depth"], result["final_cursor"]) != (21, "s999"):
        raise ValueError("expected a successor of the same warmed line")
    rows = []
    for i, identity in enumerate(result["warm"]):
        if identity["oid"] != f"c{i}":
            raise ValueError(f"missing warmup c{i}")
        names = identity["touched"]
        rows.append([f"c{i}", "warmup", names, identity["features"], identity["scores"], 100, min(2, len(names))])

    totals = {mode: dict(n=0, fresh=0, failed=0, incomplete=0) for mode in MODES}
    for i, sample in enumerate(result["scored"]):
        mode = MODES[i % 3]
        identity = sample["identity"]
        names = identity["touched"]
        counts = sample["counts"]
        selected = len(names) if mode == "candidate" else 100
        kind = "early_dispatched" if mode == "candidate" else "full_only"
        if (identity["oid"], sample["mode"], sample["kind"], sample["selected"]) != (f"s{i}", mode, kind, selected):
            raise ValueError(f"incorrect order or projection on s{i}")
        if not 1 <= len(names) <= 20 or counts["required"] != 100 or counts["reused"] != 0 or (
                counts["incomplete"] != 100 - selected or counts["passedFresh"] + counts["failed"] != selected):
            raise ValueError(f"incorrect outcomes on s{i}")
        total = totals[mode]
        total["n"] += 1
        total["fresh"] += counts["passedFresh"]
        total["failed"] += counts["failed"]
        total["incomplete"] += counts["incomplete"]
        rows.append([f"s{i}", mode, names, identity["features"], identity["scores"], selected, counts["failed"]])
    got = hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
    if got != EXPECTED:
        raise ValueError(f"native input, score or outcome identity mismatch {got}")
    print(f"P41 seed=6301 20 warmups, 39 positives, zero abstentions, depth=21 cursor=s999, digest={got}")
    print(json.dumps(totals, separators=(",", ":")))
    durations = {key: [s[key] for s in result["scored"]] for key in ("scoring_ns", "projection_ns")}
    if show_samples:
        print(json.dumps(durations, separators=(",", ":")))
    scoring = summarize("resident scoring", durations["scoring_ns"], 200)
    projection = summarize("commit-to-visible", durations["projection_ns"], 500)
    if not (scoring and projection):
        raise SystemExit("P41 latency threshold missed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="pinned packages/ci directory of the Smithers TypeScript checkout")
    parser.add_argument("--samples", action="store_true", help="include the 2,000 durations in nanoseconds")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="stage7-latency-") as tmp:
        work = Path(tmp)
        if args.reference:
            reference(args.reference, work)
        binary = build(work)
        raw = subprocess.check_output([binary], cwd=work, timeout=300)
        verify(json.loads(raw), args.samples)


if __name__ == "__main__":
    main()
