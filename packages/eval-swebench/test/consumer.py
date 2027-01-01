"""Build an independent Blood consumer for the README and pinned JS oracle."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[1]


def workspace(root, oracle):
    for name in ("canonical", "crypto", "eval-swebench"):
        dest = root / "packages" / name
        shutil.copytree(PACKAGES / name / "src", dest / "src")
        shutil.copy(PACKAGES / name / "package.blood", dest)
    (root / "workspace.blood").write_text(
        'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n'
    )
    options = 'caps: [.Stdio]\n    entry: "swe_consumer.main"' if oracle else 'caps: []'
    (root / "package.blood").write_text("""Package {
    name: "swe-consumer"
    %s
    deps: [Dep { name: "eval-swebench" }]
}
""" % options)
    (root / "src").mkdir()
    if oracle:
        shutil.copy(HERE / "consumer.blood.in", root / "src/main.blood")
    else:
        body = (HERE.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
        (root / "src/example.blood").write_text(body)
    subprocess.run(["blood", "check", "--all-errors", "src"], cwd=root, check=True)
    subprocess.run(["blood", "lint", "src"], cwd=root, check=True)


def compare(actual, expected, path):
    if isinstance(expected, dict) and isinstance(actual, dict):
        if actual.keys() != expected.keys():
            raise AssertionError((path, actual.keys() ^ expected.keys()))
        for key in expected:
            compare(actual[key], expected[key], f"{path}.{key}")
        return
    if isinstance(expected, list) and isinstance(actual, list):
        if len(actual) != len(expected):
            raise AssertionError((path, len(actual), len(expected)))
        for index, (a, b) in enumerate(zip(actual, expected)):
            compare(a, b, f"{path}[{index}]")
        return
    if isinstance(actual, bool) != isinstance(expected, bool) or actual != expected:
        raise AssertionError((path, actual, expected))


def differential(root, samples):
    if len(samples) != 96:
        raise ValueError("Incomplete synthetic oracle")
    subprocess.run(["blood", "build", "--offline", "-o", "reader"], cwd=root, check=True)
    for start in range(0, len(samples), 12):
        batch = samples[start:start + 12]
        wire = json.dumps([item["input"] for item in batch], ensure_ascii=False)
        proc = subprocess.run([root / "reader"], cwd=root, check=True, text=True,
                              input=wire, stdout=subprocess.PIPE)
        result = json.loads(proc.stdout)
        compare(result, [item["expected"] for item in batch], f"batch({start})")
        for item, output in zip(batch, result):
            for side in ("baseline", "rerun"):
                digest = hashlib.sha256(item["input"][side].encode()).hexdigest()
                if output[side]["sha256"] != digest:
                    raise AssertionError("Raw byte identity mismatch")
    print("96 synthetic ledger pairs matched, including both full comparisons, "
          "96 wave aggregates and stamp reports, the summary projection, 192 raw input identities and 96 policy digests")


def main():
    oracle = sys.argv[1:] == ["--oracle"]
    if not oracle and sys.argv[1:]:
        raise SystemExit("usage: consumer.py [--oracle]")
    samples = json.load(sys.stdin) if oracle else None
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        workspace(root, oracle)
        if oracle:
            differential(root, samples)
        else:
            for mode in ("--guard", "--asan"):
                subprocess.run(["blood", "test", "--engine", "native", mode, "src"], cwd=root, check=True)


if __name__ == "__main__":
    main()
