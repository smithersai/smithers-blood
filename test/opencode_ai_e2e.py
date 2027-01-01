"""Exercise the installed OpenCode profile against real Git objects and Blood."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def exercise(binary, root):
    top = root / "checkout"
    package = top / "packages/ai-blood"
    source = package / "src"
    source.mkdir(parents=True)
    tmp = root / "scratch"
    tmp.mkdir()
    env = {
        "HOME": str(root), "PATH": os.environ["PATH"], "TMPDIR": str(tmp),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Fixture", "GIT_COMMITTER_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "ai@example.invalid", "GIT_COMMITTER_EMAIL": "ai@example.invalid",
    }

    def git(*args):
        return subprocess.check_output(
            ["/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgSign=false", *args],
            cwd=top, env=env, timeout=30, text=True,
        ).strip()

    def commit(message):
        git("add", "-A")
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    def call(*args, code=0, cwd=top):
        result = subprocess.run(
            [binary, "opencode", "blood", *args], cwd=cwd, env=env,
            timeout=180, capture_output=True, text=True,
        )
        assert result.returncode == code, (args, result.returncode, result.stderr[:200], result.stdout[:120])
        assert not list(tmp.glob("bloody-ai-*")), "Private workspace was retained"
        if code == 2:
            assert not result.stdout and result.stderr.strip() and "private sentinel" not in result.stderr
            return result.stderr
        assert not result.stderr, result.stderr[:200]
        report = json.loads(result.stdout)
        assert report["classifier"] == "structural-prior"
        assert report["evidence"]["change"]["commit"] == git("rev-parse", "HEAD")
        assert report["opencode"]["safeHead"] is None
        assert all(row["decision"] == "run" for row in report["decisions"])
        assert len(report["decisions"]) == 2
        return report

    git("init", "--quiet", "--template=", "--initial-branch=main")
    manifest = package / "package.blood"
    original = 'Package { name: "ai", src: "src", deps: [] }\n'
    manifest.write_text(original)
    # These files must stay out of the compiler input.
    (package / "workspace.blood").write_text("invalid workspace")
    (package / "replay").mkdir()
    (package / "replay" / "extra.blood").write_text("not a declaration")
    impl = source / "calc.blood"
    impl.write_text("namespace ai;\nfn twice(x: i64) -> i64 { x + x }\n")
    (source / "case_tests.blood").write_text('''namespace ai;
test "reaches calc/a" { assert twice(3) == 6 }
test "independent" { assert 2i64 + 2 == 4 }
''')
    before = commit("base")
    impl.write_text("namespace ai;\nfn twice(x: i64) -> i64 { x * 2 }\n")
    green = commit("alternative")
    impl.write_text("private sentinel\n")
    (source / "dirty.blood").write_text("private sentinel\n")
    snapshot = git("status", "--porcelain")
    args = ("--base", "HEAD^1", "--at-ms", "321")
    preview = call(*args)
    check = call(*args, "--run")
    change = check["evidence"]["change"]
    assert change["commit"] == green and change["at"] == 321 and change["files"] == ["src/calc.blood"]
    assert preview["opencode"] == dict(packageRoot="packages/ai-blood", base=before,
                                       sourceFiles=2, native=None, safeHead=None)
    assert preview["evidence"] == check["evidence"] and preview["decisions"] == check["decisions"]
    assert sorted(r["graphDistance"] for r in change["candidates"]) == [-1, 1]
    assert check["opencode"]["native"] == dict(executed=2, passed=2, failed=0, failures=[])
    assert git("status", "--porcelain") == snapshot and impl.read_text() == "private sentinel\n"
    assert not (package / ".blood").exists()
    (source / "dirty.blood").unlink()
    impl.write_text("namespace ai;\nfn twice(x: i64) -> i64 { x + 1 }\n")
    commit("bug")
    failed = call("--run", code=1)
    assert failed["opencode"]["native"] == dict(executed=2, passed=1, failed=1,
                                                 failures=["src/case_tests.blood#ai.reaches calc/a"])
    assert failed["opencode"]["base"] is None
    assert failed["evidence"]["change"]["files"] == ["package.blood", "src/calc.blood", "src/case_tests.blood"]
    assert "repository root" in call(code=2, cwd=package)
    for bad in [("--base", "absent"), ("--base", "--run"), ("--run", "--run"),
                ("--threshold", "0.8"), ("--at-ms", "9007199254740992")]:
        call(*bad, code=2)
    manifest.write_text('Package { name: "ai", caps: [.Fs] }\n')
    commit("new host capabilities")
    assert "manifest" in call("--run", code=2)
    manifest.write_text(original)
    (source / "redirect.blood").symlink_to("calc.blood")
    commit("symlink")
    assert "source tree" in call("--run", code=2)
    assert git("status", "--porcelain") == ""
    print("OpenCode Blood passed immutable preview, full native pass and failure, policy and checkout checks.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="opencode-ai-") as folder:
        exercise(Path(sys.argv[1]).resolve(strict=True), Path(folder).resolve())
