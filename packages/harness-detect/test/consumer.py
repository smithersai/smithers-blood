"""Run an external consumer of the documented API or compare a pinned oracle stream."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[1]


def workspace(root, oracle):
    for name in ("harness", "harness-detect"):
        source = PACKAGES / name
        dest = root / "packages" / name
        shutil.copytree(source / "src", dest / "src")
        shutil.copy(source / "package.blood", dest)
    (root / "workspace.blood").write_text(
        'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n'
    )
    options = 'caps: [.Stdio]\n    entry: "harness_check.main"' if oracle else 'caps: []'
    (root / "package.blood").write_text("""Package {
    name: "harness-check"
    %s
    deps: [Dep { name: "harness" }, Dep { name: "harness-detect" }]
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


def differences(actual, expected, at):
    if type(actual) is type(expected):
        if isinstance(actual, dict) and actual.keys() == expected.keys():
            for key in expected:
                yield from differences(actual[key], expected[key], f"{at}.{key}")
            return
        if isinstance(actual, list) and len(actual) == len(expected):
            for i, (a, b) in enumerate(zip(actual, expected)):
                yield from differences(a, b, f"{at}[{i}]")
            return
        if actual == expected:
            return
    yield f"{at}: got {repr(actual)[:120]}, expected {repr(expected)[:120]}"


def compare(root, samples):
    subprocess.run(["blood", "build", "--offline", "-o", "reader"], cwd=root, check=True)
    sizes = dict(selections=384, hosts=128, texts=160)
    given = {}
    for key, size in sizes.items():
        if len(samples[key]) != size:
            raise ValueError(f"Incomplete oracle for {key}")
        given[key] = [row["input"] for row in samples[key]]
    proc = subprocess.run([root / "reader"], cwd=root, check=True, text=True,
                          input=json.dumps(given, ensure_ascii=False), stdout=subprocess.PIPE)
    result = json.loads(proc.stdout)
    expected = {key: [row["expected"] for row in samples[key]] for key in sizes}
    expected["catalog"] = samples["catalog"]
    errors = list(differences(result, expected, "output"))
    if errors:
        raise AssertionError(f"{len(errors)} differences\n" + "\n".join(errors[:20]))
    for key, size in sizes.items():
        print(f"{key} matched {size}/{size}")
    print("Full catalog and RPC contract IDs matched")


def main():
    oracle = sys.argv[1:] == ["--oracle"]
    if not oracle and sys.argv[1:]:
        raise SystemExit("usage: consumer.py [--oracle]")
    samples = json.load(sys.stdin) if oracle else None
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace(root, oracle)
        if oracle:
            compare(root, samples)
        else:
            for mode in ("--guard", "--asan"):
                subprocess.run(["blood", "test", "--engine", "native", mode, "src"], cwd=root, check=True)


if __name__ == "__main__":
    main()
