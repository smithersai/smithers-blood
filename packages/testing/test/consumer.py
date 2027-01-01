"""Run an external consumer of the documented API or compare a pinned oracle stream."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
PACKAGES = HERE.parents[1]


def workspace(root, oracle, workflow):
    names = ["canonical", "model", "crypto", "plan", "testing"]
    if workflow:
        names.extend(["flow", "engine", "run-store", "keys", "engine-store", "database", "journal"])
    for name in names:
        source = PACKAGES / name
        dest = root / "packages" / name
        shutil.copytree(source / "src", dest / "src")
        shutil.copy(source / "package.blood", dest)
    (root / "workspace.blood").write_text(
        'Workspace { members: [".", "packages/*"], toolchain: "0.0.30" }\n'
    )
    if workflow:
        # Keep the consumer and each of engine's transitive packages in
        # their own package scope during compiler test discovery.
        # The workspace launcher permits the existing SQLite dependency's
        # FFI declarations during reachability analysis. No consumer package
        # is given Unsafe or any FFI symbols.
        (root / "package.blood").write_text("""Package {
    name: "test-launcher"
    caps: []
    ffi: .Some { value: Ffi { symbols: [] } }
    deps: [
        Dep { name: "testing-consumer" },
        Dep { name: "database", allow_ffi: true },
        Dep { name: "engine-store", allow_ffi: true }
    ]
}
""")
        (root / "src").mkdir()
        (root / "src/launcher.blood").write_text("namespace launcher;\n")
        root = root / "packages" / "testing-consumer"
        root.mkdir()
    options = 'caps: [.Stdio]\n    entry: "testing_consumer.main"' if oracle else 'caps: []'
    extra = ""
    if workflow:
        options += "\n    test_caps: [.Scheduler]"
        extra = ', Dep { name: "flow" }, Dep { name: "crypto" }, Dep { name: "engine" }'
    (root / "package.blood").write_text("""Package {
    name: "testing-consumer"
    %s
    deps: [Dep { name: "testing" }, Dep { name: "model" }, Dep { name: "plan" }%s]
}
""" % (options, extra))
    (root / "src").mkdir()
    if oracle:
        shutil.copy(HERE / "consumer.blood.in", root / "src/main.blood")
    elif workflow:
        shutil.copy(HERE / "workflow.blood.in", root / "src/workflow.blood")
    else:
        body = (HERE.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
        (root / "src/example.blood").write_text(body)
    path = "packages/testing-consumer/src" if workflow else "src"
    cwd = root.parents[1] if workflow else root
    subprocess.run(["blood", "check", "--all-errors", path], cwd=cwd, check=True)
    subprocess.run(["blood", "lint", path], cwd=cwd, check=True)
    return path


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
    sizes = dict(journal=192, plans=72, replays=32)
    given = {}
    for key, size in sizes.items():
        if len(samples[key]) != size:
            raise ValueError(f"Incomplete oracle for {key}")
        given[key] = [row["input"] for row in samples[key]]
    proc = subprocess.run([root / "reader"], cwd=root, check=True, text=True,
                          input=json.dumps(given, ensure_ascii=False), stdout=subprocess.PIPE)
    result = json.loads(proc.stdout)
    expected = {key: [row["expected"] for row in samples[key]] for key in sizes}
    assert len(samples["pins"]) == 5
    expected["pins"] = samples["pins"]
    errors = list(differences(result, expected, "output"))
    if errors:
        raise AssertionError(f"{len(errors)} differences\n" + "\n".join(errors[:20]))
    for key, size in sizes.items():
        print(f"{key} matched {size}/{size}")
    print("5/5 complete pin transcripts matched")


def reject_ambient_service(root):
    # A stored function cannot borrow an effect from its caller, even if
    # that caller provides the capability. Check this in the external package.
    (root / "src/not_pure.blood").write_text("""
namespace impure_plan;

service Input { fn raw() -> str; }
layer Fixture: Input { fn raw() -> str { "[]" } }

fn inspect() -> Result<smithers.testing.Plan, smithers.testing.Error> needs { Input } {
    try smithers.testing.decode_plan(Input.raw())
}

test "an ambient service must not cross the stored function boundary" {
    provide { Fixture } { let _ = smithers.testing.expect_pure(inspect)? }
}
""")
    result = subprocess.run(["blood", "check", "--all-errors", "src"], cwd=root, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode == 0 or "second_class_closure" not in result.stdout:
        raise AssertionError(f"Expected a stored-function service refusal. Got {result.stdout}")
    print("Ambient-service planning callback refused at compile time")


def main():
    oracle = sys.argv[1:] == ["--oracle"]
    workflow = sys.argv[1:] == ["--workflow"]
    if not (oracle or workflow) and sys.argv[1:]:
        raise SystemExit("usage: consumer.py [--oracle|--workflow]")
    samples = json.load(sys.stdin) if oracle else None
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = workspace(root, oracle, workflow)
        if oracle:
            compare(root, samples)
        else:
            for mode in ("--guard", "--asan"):
                subprocess.run(["blood", "test", "--engine", "native", mode, "--all-reaching", path], cwd=root, check=True)

            if not workflow:
                reject_ambient_service(root)


if __name__ == "__main__":
    main()
