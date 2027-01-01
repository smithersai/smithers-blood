"""Offline receipt arithmetic over entirely synthetic data. No project is executed."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(text):
    return sha256(text.encode()).hexdigest()


def example():
    roster = [dict(index=i, repo=f"fake/repo-{i}", sha=digest(str(i))[:40]) for i in range(1, 10001)]
    pins = [dict(row, stratum="original" if row["index"] <= 1000 else "extension", sealed=i % 5 == 0)
            for i, row in enumerate(roster[::10])]
    pin_hash = digest(compact([[p[k] for k in ("index", "repo", "sha", "stratum", "sealed")] for p in pins]))
    files = []

    def record(name, obj):
        # Whitespace, Unicode and the final newline participate in the digest.
        files.append(dict(path=name, body=compact(obj) + "\r\n"))
        return dict(path=name, sha256=digest(files[-1]["body"]))

    frozen = dict(roster=record("roster", roster), groups=record("groups", {"name": "試験"}),
                  candidate="synthetic", bundle="fixture", sampler="example", hardwareClass="test", seed=20270101)
    manifest = dict(v=1, campaign="rrg-1000", frozen=frozen, pins=pins, evidence="rows", sandboxReceipt="sandbox",
                    audit="audit", performance="performance", recovery="recovery", reviews=["a", "b"])
    record("sandbox", dict(v=1, kind="sandbox-attestation", provider="cloudflare", pins=pin_hash, count=1000,
                           hostSecrets=0, sharedCaches=0, cloneInsideContainer=True))
    common = dict(v=1, candidate="synthetic", pins=pin_hash)
    record("audit", dict(common, kind="hack-audit", perRepoHacks=0))
    interval = dict(lower95=1.1, upper95=1.4, repositories=850)
    record("performance", dict(common, kind="paired-performance", wallTime=interval, runnerMs=interval,
                               unexplainedCohortRegressions=0))
    record("recovery", dict(common, kind="incident-recovery", incidents=2, recovered=1, safeHalted=1,
                            unrecovered=0, lostValidPatches=0))
    for reviewer in ("a", "b"):
        record(reviewer, dict(common, kind="R0", reviewer=reviewer, verdict="RELEASE_APPROVED"))
    for i, pin in enumerate(pins):
        record(f"rows/{pin['index']}.json", dict(v=1, index=pin["index"], repo=pin["repo"], sha=pin["sha"],
               terminal="completed" if i < 850 else "refused", baselineRunnable=True, exclusion=None,
               cleanAttach=i < 850, internalError=False, falseGreens=0, checkoutWrites=0,
               sandbox=dict(provider="cloudflare", container=f"fake-{i}")))
    return dict(manifest=compact(manifest), files=files)


def check(binary, cwd):
    args = [binary, "factory", "evaluate"]

    def run(snapshot, expected, profile=None):
        data = snapshot if isinstance(snapshot, bytes) else compact(snapshot).encode()
        command = args if profile is None else [*args, "--profile", profile]
        proc = subprocess.run(command, input=data, capture_output=True, cwd=cwd, timeout=45)
        assert proc.returncode == expected and not proc.stderr, (proc.returncode, proc.stderr[:200], proc.stdout[:300])
        verdict = json.loads(proc.stdout)
        assert verdict["exit"] == expected
        assert verdict["outcome"] == ["floors_met", "failed", "incomplete"][expected]
        if expected == 2:
            assert verdict["missing"] and not verdict["floors"] and verdict["funnel"] is None
            assert verdict["passed"] == 0 and verdict["failed"] == []
        return verdict

    snapshot = example()
    yes = run(snapshot, 0)
    assert yes["passed"] == len(yes["floors"]) == 14 and yes["failed"] == []
    assert yes["funnel"]["all"]["cleanAttach"] == 850 and yes["funnel"]["sealed"]["pins"] == 200
    first = snapshot["files"][8]
    first["body"] = first["body"].replace('"cleanAttach":true', '"cleanAttach":false')
    no = run(snapshot, 1)
    assert no["passed"] == 13 and no["floors"][4]["held"] is False
    first["body"] = first["body"].replace('"v":1', '"v":1,"v":1')
    run(snapshot, 2)
    snapshot["files"].pop(8)
    run(snapshot, 2)
    for malformed in (b"", b"\xff", b'{"manifest":"{}","manifest":"{}","files":[]}', b'{}' + b' ' * (8 << 20)):
        run(malformed, 2)
    profile_cases(run)
    for extra in (["--profile"], ["--profile", "unknown"], ["--profile", "release", "--profile", "mechanics"],
                  ["--profile=release"], ["--profile", "release", "junk"]):
        proc = subprocess.run([*args, *extra], input=b"", capture_output=True, cwd=cwd, timeout=45)
        assert proc.returncode == 2 and not proc.stdout and b"--profile" in proc.stderr
    assert not list(cwd.iterdir())
    assert b"factory evaluate" in subprocess.check_output([binary, "--help"], cwd=cwd)
    print("Synthetic campaign passed all 14 floors at 850, failed one at 849, rejected inconsistent snapshots.")


def profile_cases(run):
    # Every value including the attestation is invented. Even the branch
    # that states simulated:false exercises wire semantics, never custody.
    snapshot = example()
    assert run(snapshot, 0, "mechanics") == run(snapshot, 0)
    missing = run(snapshot, 2, "release")["missing"]
    assert len(missing) == 2 and "simulated: false" in missing[0] and "no evidence digest" in missing[1]
    manifest = json.loads(snapshot["manifest"])
    files = {doc["path"]: doc for doc in snapshot["files"]}

    def update(path, **patch):
        doc = files[path]
        doc["body"] = compact({**json.loads(doc["body"]), **patch}) + "\r\n"

    def attest(flag=False):
        lines = []
        for pin in manifest["pins"]:
            i = pin["index"]
            lines.append(f"{i} {digest(files[f'rows/{i}.json']['body'])}")
        update("sandbox", evidence=digest("\n".join(lines)), simulated=flag)

    attest()
    snapshot["files"].reverse()
    run(snapshot, 2)  # Added fields are inadmissible in the original contract.
    assert run(snapshot, 0, "release")["passed"] == 14
    files["rows/1.json"]["body"] += " "
    for mode in ("mechanics", "release"):
        assert run(snapshot, 2, mode)["missing"] == [
            "sandbox attestation names other evidence than these pin receipts"
        ]
    update("rows/1.json", cleanAttach=False)
    attest()
    assert run(snapshot, 1, "release")["passed"] == 13
    update("rows/1.json", cleanAttach=True, simulated=True)
    update("rows/11.json", simulated=True)
    for path in ["audit", "performance", "recovery", "a", "b"]:
        update(path, simulated=True)
    attest(True)
    run(snapshot, 0, "mechanics")
    gaps = run(snapshot, 2, "release")["missing"]
    assert gaps[0].startswith("2 simulated pin") and len(gaps) == 8
    assert "review 2" in gaps[6] and "simulated: false" in gaps[7]
    update("audit", simulated=None)
    assert "hack audit" in run(snapshot, 2, "mechanics")["missing"][0]
    update("audit", simulated=False)
    update("sandbox", simulated="false")
    run(snapshot, 2, "release")
    update("sandbox", simulated=False, evidence=None)
    run(snapshot, 2, "mechanics")
    attest()
    body = files["rows/1.json"]["body"]
    files["rows/1.json"]["body"] = body.replace('"simulated":true', r'"simulated":true,"simulat\u0065d":false')
    attest()
    run(snapshot, 2, "mechanics")
    for raw in (b"\xff", b"{}", b'{}' + b' ' * (8 << 20)):
        run(raw, 2, "release")
    print("Both evaluation profiles checked with synthetic data only. No release attested.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(sys.argv[1]).resolve(strict=True), Path(folder))
