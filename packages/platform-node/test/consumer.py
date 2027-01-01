"""Build a Stdio-only consumer and optionally run the pinned Smithers host oracle."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import shutil
from subprocess import run
import tempfile


HERE = Path(__file__).resolve().parent
UPSTREAM = "02d513daffc561af71ec71590ef6dd926e4ba321c872ecfd013c2c328701910b"


def cases():
    claimants = [None, {"hostId": "host", "pid": 7}]
    for name, pid, nonce in product(("host", "remote"), (7, 12), ("old", "new")):
        claimants.append({"hostId": name, "pid": pid, "nonce": nonce})
    for lease, probe, name, pid, nonce, answer, claimant in product(
        (False, True), (False, True), ("host", "remote"), (0, 7, 2_147_483_647),
        (None, "", "old"), ("ok", "ESRCH", "EPERM", "EINVAL", "string", "null"), claimants
    ):
        owner = {"hostId": name, "pid": pid}
        if nonce is not None:
            owner["nonce"] = nonce
        row = dict(lease=lease, probe=probe, owner=owner, answer=answer)
        if claimant is not None:
            row["claimant"] = claimant
        yield row


def expected(row):
    owner = row["owner"]
    other = row.get("claimant", {})
    if owner["hostId"] != "host":
        return dict(alive=not row["lease"], trace="")
    if owner["pid"] == 0:
        return dict(alive=True, trace="")
    shared = all(owner[key] == other.get(key) for key in ("pid", "hostId"))
    different = "nonce" in owner and "nonce" in other and owner["nonce"] != other["nonce"]
    if shared and different and not row["probe"]:
        return dict(alive=False, trace="")
    return dict(alive=row["answer"] != "ESRCH", trace=str(owner["pid"]) + "\n")


def results(root, command, rows):
    data = "".join(json.dumps(row) + "\n" for row in rows)
    given = run(command, cwd=root, input=data, text=True, capture_output=True, timeout=90)
    if given.returncode or given.stderr:
        raise RuntimeError(f"{command} exited {given.returncode}: {given.stderr[:1000]}")
    return [json.loads(line) for line in given.stdout.splitlines()]


def check(root, reference):
    (root / "workspace.blood").write_text('Workspace { members: [".", "library"], toolchain: "0.0.30" }\n')
    (root / "package.blood").write_text(
        'Package { name: "observer", entry: "pid_check.main", caps: [.Stdio], '
        'deps: [Dep { name: "platform-node" }] }\n')
    shutil.copytree(HERE.parent / "src", root / "library/src")
    shutil.copy(HERE.parent / "package.blood", root / "library")
    (root / "src").mkdir()
    shutil.copy(HERE / "consumer.blood.in", root / "src/consumer.blood")
    run(["blood", "lint", "src"], cwd=root, check=True, timeout=100)
    run(["blood", "build", "--offline", "-o", "observer"], cwd=root, check=True, timeout=120)
    rows = list(cases())
    blood = results(root, [root / "observer"], rows)
    for i, (row, answer) in enumerate(zip(rows, blood, strict=True)):
        assert answer == expected(row), (i, row, answer, expected(row))
    print(f"{len(rows)} PID policy cases, {sum(bool(row['trace']) for row in blood)} signal-zero calls")
    # The second package exercises the README against this process. Keep
    # Process out of the package that drives the synthetic comparison.
    (root / "package.blood").write_text(
        'Package { name: "example", caps: [], test_caps: [.Process], '
        'deps: [Dep { name: "platform-node" }] }\n')
    example = (HERE.parent / "README.md").read_text().split("```blood\n", 1)[1].split("```", 1)[0]
    (root / "src/consumer.blood").write_text(
        'namespace example;\ntest "live host" { provide { std.sys.SystemProcess } {\n' + example + '} }\n')
    run(["blood", "test", "--offline", "--guard", "--engine", "native", "src"],
        cwd=root, check=True, timeout=120)
    if reference:
        source, modules = map(Path, reference)
        raw = source.read_bytes()
        if sha256(raw).hexdigest() != UPSTREAM:
            raise ValueError("Expected HostLiveness.ts from ab9230be5")
        effect = json.loads((modules / "effect/package.json").read_text())
        if effect["version"] != "4.1.1":
            raise ValueError("Expected the pinned Effect version")
        (root / "HostLiveness.ts").write_bytes(raw)
        shutil.copy(HERE / "reference.ts", root)
        (root / "node_modules").symlink_to(modules.resolve(), target_is_directory=True)
        ts = results(root, ["bun", "--no-install", "--no-env-file", "reference.ts"], rows)
        for i, (row, original, actual) in enumerate(zip(rows, ts, blood, strict=True)):
            assert original == actual, (i, row, original, actual)
        print(f"Smithers ab9230be5 matched {len(ts)} decisions and exact PID probe transcripts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", nargs=2, metavar=("HOST_LIVENESS_TS", "NODE_MODULES"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pid-observer-") as directory:
        check(Path(directory), args.reference)
