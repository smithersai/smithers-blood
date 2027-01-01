"""Build a signed, fixture-only CLI and exercise fresh processes offline."""

from contextlib import closing
import hashlib
import hmac
import json
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import tempfile

TEST = Path(__file__).resolve().parent
ROOT = TEST.parents[4]
DEMO = Path("examples/ci/comparison")


def build(work):
    # Only Blood sources and manifests. Keep the original checkout untouched.
    for folder in ("src", "packages", "examples"):
        for source in (ROOT / folder).rglob("*.blood"):
            target = work / source.relative_to(ROOT)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source, target)
    for manifest in ("package.blood", "workspace.blood", "package.lock"):
        shutil.copyfile(ROOT / manifest, work / manifest)
    shutil.copyfile(TEST / "signing_cli.blood.in", work / DEMO / "src/main.blood")
    binary = work / "signed-comparison"
    subprocess.run(["blood", "lint", str(DEMO / "src")], cwd=work, check=True, timeout=120)
    subprocess.run(["blood", "build", "--frozen", "--dev", "trusted_comparison.main", "-o", str(binary)],
                   cwd=work, check=True, timeout=300)
    return binary


def exercise(binary, folder):
    fixture = runpy.run_path(str(ROOT / DEMO / "check.py"))
    env = fixture["isolated"](folder)
    repo = folder / "comparison"
    oid = fixture["begin"](repo, env)
    state = folder / "state"

    def run(*args, code=0):
        result = subprocess.run([binary, *args, "--json"], cwd=repo, env=env, capture_output=True, timeout=60)
        assert b"a" * 64 not in result.stdout + result.stderr
        assert b"issuerKeyId" not in result.stdout and b"signature" not in result.stdout
        assert result.returncode == code and not result.stderr, (args, result.returncode)
        return json.loads(result.stdout)

    def receipts():
        return {p.name: p.read_bytes() for p in (state / "receipts").glob("receipt-*.json")}

    assert run("attach", "--history", "1", "--key", "attach")["oid"] == oid
    probe = run("check", "--unsafe", "--key", "probe")["operation"]
    assert probe["state"] == "done" and run("status")["safeHead"] is None
    passed = run("verify", "--key", "approved")
    assert passed["state"] == "done" and passed["proof"]["id"] != probe["proof"]["id"]
    assert run("status")["safeHead"] == passed["proof"]
    other = fixture["commit"](repo, env, "different\n", "failing fixture")
    failed = run("check", "--unsafe", "--key", "red", code=1)
    assert failed["state"] == "failed" and failed["oid"] == other
    before, seq = receipts(), run("status")["seq"]
    assert len(before) == 3
    for original, args, status in [(passed, ["verify", oid], 0), (failed, ["check", "--unsafe"], 1)]:
        held = run(*args, "--key", original["key"], code=3)
        assert held["code"] == "incomplete" and " op " in held["remedy"]
        assert run("op", original["id"], code=status) == original
    assert receipts() == before and run("status")["seq"] == seq
    assert run("status")["safeHead"] == passed["proof"]
    with closing(sqlite3.connect(state / "l1/l1.sqlite")) as db:
        rows = db.execute("SELECT result FROM l1_effect WHERE status='settled'").fetchall()
    proofs = []
    for (raw,) in rows:
        body = json.loads(raw)
        if isinstance(body, dict):
            proofs.append(body.get("reply", body)["payload"])
    assert len(proofs) == 3
    assert {p["id"] for p in proofs} >= {passed["proof"]["id"], probe["proof"]["id"]}
    # The synthetic proof records use ASCII field names and integer numbers.
    # Confirm the wire identity and tag independently of both Blood call sites.
    for proof in proofs:
        assert proof["issuerKeyId"] == "line-key-1"
        body = {k: v for k, v in proof.items() if k not in ("id", "signature")}
        wire = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        identity = hashlib.sha256(wire).hexdigest()
        assert identity == proof["id"]
        expected = hmac.digest(b"a" * 64, identity.encode("ascii"), "sha256").hex()
        assert hmac.compare_digest(expected, proof["signature"])
    assert all(b"a" * 64 not in p.read_bytes() for p in state.rglob("*") if p.is_file())
    print("Signed CLI passed with three immutable receipts, one verified anchor and no dispatch on replay")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="signed-cli-") as temporary:
        root = Path(temporary).resolve()
        exercise(build(root / "workspace"), root)
