"""Exercise the http.Client profile on two files from a pinned OpenCode checkout.

Pass smithers-ci, packages/ai-blood and the directory populated by blood pkg fetch.
Only the package manifest and dependency lock are read. The tests create their
own Git history and never depend on a provider, API credentials or network.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


MANIFEST = "0c81909526bfa9bec1c3336444d1f98179d0367de27922a56c4ee2e024aa77b0"
LOCK = "ab253e69ea55ec036bb5900c016f012894f4764ba5114604784887af91ec0f95"


def pinned(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Expected the ai package from OpenCode #78038")
    return data


def exercise(binary, package, cache, root):
    manifest = pinned(package / "package.blood", MANIFEST)
    lock = pinned(package / "package.lock", LOCK)
    repo = root / "project"
    ai = repo / "packages/ai-blood"
    src = ai / "src"
    src.mkdir(parents=True)
    scratch = root / "tmp"
    scratch.mkdir()
    env = dict(HOME=str(root), TMPDIR=str(scratch), PATH=os.environ["PATH"],
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="AI fixture", GIT_COMMITTER_NAME="AI fixture",
               GIT_AUTHOR_EMAIL="fixture@example.invalid", GIT_COMMITTER_EMAIL="fixture@example.invalid",
               BLOOD_PKG_CACHE=str(cache), BLOOD_OFFLINE="1")

    def git(*args):
        out = subprocess.check_output(["/usr/bin/git", "-c", "core.hooksPath=/dev/null",
                                       "-c", "commit.gpgSign=false", *args], cwd=repo, env=env, timeout=20)
        return out.decode().strip()

    def commit(message):
        git("add", "-A")
        git("commit", "-qm", message)

    def invoke(*args, expected=0, data=None):
        proc = subprocess.run([binary, "opencode", "blood", *args], input=data, cwd=repo, env=env,
                              capture_output=True, timeout=180)
        assert proc.returncode == expected, (args, proc.returncode, proc.stderr[:200])
        assert not list(scratch.glob("bloody-ai-*"))
        assert b"sentinel" not in proc.stdout + proc.stderr
        if expected == 2:
            assert not proc.stdout and proc.stderr
            return proc.stderr
        assert proc.stdout and not proc.stderr
        return proc.stdout

    git("init", "-q", "--template=", "--initial-branch=main")
    meta = ai / "package.blood"
    pin = ai / "package.lock"
    meta.write_bytes(manifest)
    (src / "fixture.blood").write_text('namespace ai;\nfn twice(n: i64) -> i64 { n + n }\ntest "offline" { assert twice(1) == 2 }\n')
    (ai / "workspace.blood").write_text("invalid sentinel")
    opts = ["--http-cache", str(cache)]
    commit("No lock")
    assert b"package.lock" in invoke(*opts, expected=2)
    pin.write_bytes(lock)
    commit("Add reviewed lock")
    assert b"--http-cache" in invoke(expected=2)
    assert b"separate" in invoke("--http-cache", str(repo), expected=2)
    invoke("--http-cache", "local", expected=2)
    # Supplying a different, empty cache must override the inherited populated one.
    empty = root / "empty"
    empty.mkdir()
    invoke("--http-cache", str(empty), expected=2)
    pin.write_text("dirty sentinel")
    before = git("status", "--porcelain")
    for flags, files in [([], ["package.blood", "package.lock", "src/fixture.blood"]),
                         (["--base", "HEAD^1", "--run"], ["package.lock"])]:
        raw = invoke(*opts, *flags)
        report = json.loads(raw)
        project = report["opencode"]
        assert project["packageLockSha256"] == LOCK and project["sourceFiles"] == 1
        assert project["safeHead"] is None
        assert report["evidence"]["change"]["files"] == files
        assert len(report["decisions"]) == 1 and report["decisions"][0]["mandatory"]
        assert report["decisions"][0]["decision"] == "run"
        if flags:
            assert project["native"] == dict(executed=1, passed=1, failed=0, failures=[])
        else:
            assert project["native"] is None
        assert invoke("render", data=raw).startswith(b"<!doctype html>")
        project.pop("packageLockSha256")
        invoke("render", data=json.dumps(report).encode(), expected=2)
    assert git("status", "--porcelain") == before and pin.read_text() == "dirty sentinel"
    pin.write_bytes(lock + b"\n")
    commit("Different lock")
    assert b"package.lock" in invoke(*opts, "--run", expected=2)
    pin.write_bytes(lock)
    meta.write_bytes(manifest + b"\n")
    commit("Different manifest")
    assert b"manifest" in invoke(*opts, expected=2)
    meta.write_bytes(manifest)
    pin.unlink()
    pin.symlink_to("package.blood")
    commit("Symbolic lock")
    invoke(*opts, "--run", expected=2)
    print("Verified the offline HTTP profile, both reports, explicit cache, metadata and refusal paths")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "package", "cache"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="http-fixture-") as tmp:
        exercise(args.binary.resolve(strict=True), args.package, args.cache.resolve(strict=True), Path(tmp))
