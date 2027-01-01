"""Exercise the installed Blood CLI. Only Git, Bun, and Python's standard library are needed."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

cli = Path(sys.argv[1]).resolve(strict=True)
with TemporaryDirectory(prefix="opencode-proof-") as temp:
    repo = Path(temp)
    home = repo / ".git" / "home"

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    def run(*args, code=0, **env):
        result = subprocess.run(
            [cli, "opencode", "--base", "HEAD^", *args], cwd=repo,
            capture_output=True, text=True, timeout=30,
            env={"PATH": os.environ["PATH"], "HOME": str(home), **env},
        )
        assert result.returncode == code, (args, result.stderr, result.stdout[:500])
        if code == 2:
            assert result.stderr and not result.stdout
            return
        report = json.loads(result.stdout)
        assert report["exitCode"] == code and report["commit"] == git("rev-parse", "HEAD")
        assert report["base"] == git("rev-parse", "HEAD^")
        return report

    git("init", "--quiet")
    home.mkdir()
    git("config", "user.name", "Fixture")
    git("config", "user.email", "ci@example.invalid")
    p = repo / "packages" / "util"
    src = p / "src"
    src.mkdir(parents=True)
    (p / "package.json").write_text('{"scripts":{"test":"bun test src --timeout 5000 --only-failures"}}')
    (p / "outside.test.ts").write_text('throw Error("unexpected directory")')
    (p / "flag.json").write_text('{"ok":true}')
    a = src / "basic case.test.ts"
    b = src / "dynamic.test.ts"
    a.write_text('import {expect,test} from "bun:test"; test("edited",()=>expect(1).toBe(1))')
    b.write_text('import {expect,test} from "bun:test"; test("read",async()=>expect((await Bun.file("flag.json").json()).ok).toBe(true))')
    git("add", ".")
    git("commit", "-qm", "base")
    (p / "flag.json").write_text('{"ok":false}')
    a.write_text(a.read_text() + "\n// edited\n")
    git("add", ".")
    git("commit", "-qm", "edit")
    flags = ["--threshold", "1", "--targets", "packages/util"]
    preview = run(*flags)
    assert preview["total"] == 2 and preview["selected"] == 1 and "result" not in preview
    assert [d["reason"] for d in preview["decisions"]] == ["edited", "predicted-skip"]
    assert preview["factory"]["status"] == "speculative"
    heads = preview["factory"]["heads"]
    assert heads["unsafeHead"] == heads["pending"] == preview["commit"]
    assert heads.get("safeHead") is None and heads["seq"] == 1 and len(heads["chain"]) == 64
    replay = run(*flags, "--at-ms", str(preview["scoredAtMs"]))
    assert replay["decisions"] == preview["decisions"] and replay["factory"] == preview["factory"]
    result = run(*flags, "--run", "--audit", code=1)
    assert result["syntaxHits"] == 3 and result["syntaxMisses"] == 0, result
    assert not result["result"]["failed"] and result["audit"]["failed"] and result["falseGreen"]
    assert result["result"]["batches"][0]["files"] == ["./src/basic case.test.ts"]
    assert result["audit"]["batches"][0]["files"] == ["./src/dynamic.test.ts"]
    disabled = run(*flags, "--run", code=1, SMITHERS_PREDICTIVE_CI="OFF")
    assert disabled["disabled"] and disabled["selected"] == 2 and disabled["result"]["failed"]
    # The switch follows ECMAScript trim(). A BOM is whitespace and NEL is not.
    for setting in [{"SMITHERS_PREDICTIVE_CI": "\ufeffDisabled\u3000"},
                    {"SMITHERS_CI_PREDICTIVE_OFF": "\u2001on\ufeff"}]:
        off = run(*flags, **setting)
        assert off["disabled"] and off["selected"] == off["total"] == 2
    enabled = run(*flags, SMITHERS_CI_PREDICTIVE_OFF="\u0085yes")
    assert not enabled["disabled"] and enabled["selected"] == 1
    (src / "new.test.ts").write_text('throw Error("only plan")')
    dirty = run(*flags)
    assert dirty["selected"] == 2 and dirty["factory"]["status"] == "dirty"
    assert dirty["factory"].get("heads") is None
    (src / "new.test.ts").unlink()
    git("restore", "--source=HEAD^", "--worktree", "packages/util")
    empty = run(*flags, "--run")
    assert empty["selected"] == 0 and empty["result"]["batches"] == []
    config = repo / ".git/smithers-ci/predictive/config.json"
    config.write_text('{"enabled":true,"mandatory":{"mandatoryPatterns":["**/dynamic.test.ts"]}}')
    run(*flags, code=2)
    config.unlink()
    run("--model", str(p / "flag.json"), code=2)
    run("--targets", "packages/missing", code=2)
    run("--threshold", "-1", code=2)
    run("--at-ms", "9007199254740992", code=2)
    run("--audit", code=2)
    run("--base", "nonexistent", code=2)
print("OpenCode selector passed preview, filters, cache, false green, failure, mandatory, kill switch and invalid requests.")
