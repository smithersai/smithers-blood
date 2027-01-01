"""Exercise the built example in an isolated repository, without external services."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


binary = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix="opencode-inspection-") as directory:
    root = Path(directory).resolve()
    checkout = root / "checkout"
    scratch = root / "private"
    checkout.mkdir()
    scratch.mkdir(mode=0o700)
    env = {
        "HOME": str(root), "PATH": os.environ["PATH"], "LANG": "C",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_OPTIONAL_LOCKS": "0", "GIT_ALLOW_PROTOCOL": "",
    }

    def git(*args):
        return subprocess.check_output([
            "git", "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
            "-c", "core.hooksPath=/dev/null", *args,
        ], cwd=checkout, env=env, timeout=15).decode().strip()

    def run(parent=scratch, platform="linux-x64", success=True):
        result = subprocess.run(
            [binary, checkout, parent, platform], env=env, cwd=root,
            capture_output=True, timeout=30,
        )
        if not success:
            assert result.returncode and result.stderr and not result.stdout
            assert bytes(root) not in result.stderr
            return
        assert result.returncode == 0 and not result.stderr, result.stderr
        assert result.stdout.count(b"\n") == 1
        assert b"PRIVATE" not in result.stdout
        assert not list(parent.iterdir())
        return json.loads(result.stdout)

    git("init", "-q", "--initial-branch=main")
    workflow = checkout / ".github/workflows/ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("""on: push
jobs:
  build:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        version: [1, "1"]
    steps:
      - name: Test
        run: touch PRIVATE_OUTPUT
  token:
    runs-on: ubuntu-latest
    steps:
      - run: echo PRIVATE_BODY
        env:
          TOKEN: ${{ secrets.PRIVATE_TOKEN }}
""")
    workflow.with_name("release.yml").write_text(
        "on: release\njobs: {publish: {steps: [{run: PRIVATE_RELEASE}]}}\n"
    )
    git("add", ".")
    git("commit", "-qm", "fixture")
    git("checkout", "-q", "--detach")
    head = git("rev-parse", "HEAD")
    workflow.write_text("unstaged changes\n")
    before = git("status", "--porcelain")
    result = run()
    assert result == run()
    assert result["commit"] == head and result["platform"] == "linux-x64"
    assert set(result) == {"commit", "platform", "inspectionDigest", "current"}
    rows = result["current"]
    assert len(rows) == 4 and len({row["obligation"] for row in rows}) == 4
    for row, version in zip(rows[:2], [1, "1"]):
        origin = dict(
            source=".github/workflows/ci.yml", job="build", event="push",
            step="Test", machine="ubuntu-latest", requiredBy=[],
            matrixTyped=digest(["matrix", {"version": version}]),
        )
        assert row["obligation"] == digest(["obligation", origin])
        assert row["matrix"] == origin["matrixTyped"] and row["blocker"] is None
    assert rows[2]["blocker"] == "secret"
    assert rows[3]["condition"] == "no" and rows[3]["conditionProof"] == digest(
        ["trigger", ".github/workflows/release.yml", ["release"]]
    )
    other = run(platform="darwin-arm64")
    assert other["current"][0]["blocker"] == "runs_on:ubuntu-latest"
    assert other["inspectionDigest"] != result["inspectionDigest"]
    assert git("rev-parse", "HEAD") == head and git("status", "--porcelain") == before
    assert workflow.read_text() == "unstaged changes\n"

    inside = checkout / "inside"
    inside.mkdir(mode=0o700)
    run(inside, success=False)
    assert not list(inside.iterdir())
    inside.rmdir()
    collision = scratch / "inspection.git"
    collision.write_text("owned by caller")
    run(success=False)
    assert collision.read_text() == "owned by caller"
    collision.unlink()
    scratch.chmod(0o755)
    run(success=False)
    scratch.chmod(0o700)
    run(platform="invalid", success=False)

    # A failure after isolation must release only the inspector's own clone.
    workflow.write_text(
        "on: push\njobs: {test: {runs-on: ubuntu-latest, steps: "
        "[{run: make, working-directory: ../outside}]}}\n"
    )
    git("commit", "-qam", "unsafe working directory")
    run(success=False)
    assert not list(scratch.iterdir()) and not git("status", "--porcelain")
print("Verified typed workflow IDs, redaction, platform selection and checkout isolation.")
