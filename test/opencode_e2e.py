"""Exercise the installed Blood CLI. Only Git, Bun, and Python's standard library are needed."""
from copy import deepcopy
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

    def render(payload, *, code=0):
        title = "Query <&> labels </script> @@PLAN@@"
        cmd = [cli, "opencode", "render", "--pr", "17", "--title", title]
        result = subprocess.run(
            cmd, cwd=home, capture_output=True, text=True, timeout=20,
            input=json.dumps(payload) if isinstance(payload, dict) else payload,
            env={"PATH": "/absent", "HOME": str(home)},
        )
        assert result.returncode == code, (result.returncode, result.stderr, result.stdout[:80])
        if code:
            assert not result.stdout and result.stderr and "private sentinel" not in result.stderr
            return
        html = result.stdout
        assert not result.stderr and html.startswith("<!doctype html>") and html.count("</script>") == 2
        assert "private sentinel" not in html and "default-src 'none'" in html
        raw = html.split('<script id="data" type="application/json">')[1].split("</script>")[0]
        assert not set(raw) & set("<>&")
        doc = json.loads(raw)
        assert doc["labels"] == {"pr": "17", "title": title}
        assert doc["dirty"] == (payload["factory"]["status"] == "dirty")
        assert doc["commit"] == payload["commit"]
        for field in ("decisions", "result", "audit", "falseGreen", "base", "threshold", "exitCode"):
            assert doc["bun"].get(field) == payload.get(field), field
        assert "factory" not in doc["bun"]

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
    # The threshold is deliberately maximal. A literal read informs the
    # model but does not guarantee selection, so the audit remains essential.
    assert preview["decisions"][1]["distance"] == 1, preview["decisions"][1]
    assert preview["factory"]["status"] == "speculative"
    heads = preview["factory"]["heads"]
    assert heads["unsafeHead"] == heads["pending"] == preview["commit"]
    assert heads.get("safeHead") is None and heads["seq"] == 1 and len(heads["chain"]) == 64
    render(dict(preview, diagnostics="private sentinel"))
    replay = run(*flags, "--at-ms", str(preview["scoredAtMs"]))
    assert replay["decisions"] == preview["decisions"] and replay["factory"] == preview["factory"]
    result = run(*flags, "--run", "--audit", code=1)
    assert result["syntaxHits"] == 3 and result["syntaxMisses"] == 0, result
    assert not result["result"]["failed"] and result["audit"]["failed"] and result["falseGreen"]
    assert result["result"]["batches"][0]["files"] == ["./src/basic case.test.ts"]
    assert result["audit"]["batches"][0]["files"] == ["./src/dynamic.test.ts"]
    render(result)
    render(dict(result, falseGreen=False), code=2)
    render(dict(result, exitCode=0), code=2)
    render(dict(result, audit=result["result"]), code=2)
    render(dict(result, result=None), code=2)
    render(dict(result, result=dict(result["result"], batches=[])), code=2)
    render(dict(result, factory=dict(result["factory"], heads=dict(heads, safeHead=result["commit"]))), code=2)
    render(dict(result, threshold=0.0), code=2)
    render(json.dumps(result).replace('"exitCode": 0', '"exitCode": 0, "exitCode": 0', 1), code=2)
    rendered_batch = result["result"]["batches"][0]
    for invalid in ({"files": rendered_batch["files"] * 2}, {"project": "."}, {"elapsedMs": -1},
                    {"files": ["./src/dynamic.test.ts"]}, {"files": ["src/basic case.test.ts"]}):
        batch = dict(rendered_batch, **invalid)
        render(dict(result, result=dict(result["result"], batches=[batch])), code=2)
    disabled = run(*flags, "--run", code=1, SMITHERS_PREDICTIVE_CI="OFF")
    assert disabled["disabled"] and disabled["selected"] == 2 and disabled["result"]["failed"]
    render(disabled)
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
    render(dirty)
    (src / "new.test.ts").unlink()
    git("restore", "--source=HEAD^", "--worktree", "packages/util")
    empty = run(*flags, "--run")
    assert empty["selected"] == 0 and empty["result"]["batches"] == []
    render(empty)
    audit = run(*flags, "--run", "--audit")
    assert audit["falseGreen"] is False and not audit["audit"]["failed"]
    render(audit)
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

# Reuse the installed CLI helpers with a separate repository. A deleted
# module must affect planning without executing any of these imports.
with TemporaryDirectory(prefix="opencode-deleted-") as temp:
    repo = Path(temp)
    home = repo / ".git" / "home"
    src = repo / "src"
    src.mkdir()
    git("init", "--quiet", "--template=")
    home.mkdir()
    git("config", "user.name", "Fixture")
    git("config", "user.email", "ci@example.invalid")

    def plan():
        return run("--threshold", "1", "--at-ms", "1798784243054")

    (repo / "package.json").write_text('{"scripts":{"test":"bun test"}}')
    source = src / "a.ts"
    source.write_text("export const value = 1")
    (src / "b.test.ts").write_text("import './a'")
    (src / "bridge.ts").write_text("export * from './a.js'")
    (src / "c.spec.ts").write_text("import './bridge'")
    (src / "d.test.ts").write_text("import './never-existed'")
    git("add", ".")
    git("commit", "-qm", "base")
    git("rm", "--cached", "-q", "src/a.ts")
    git("commit", "-qm", "remove module")
    # A path dropped from the index can still be a regular untracked source.
    present = plan()
    assert present["factory"]["status"] == "dirty" and present["changed"] == ["src/a.ts"]
    assert [r["distance"] for r in present["decisions"]] == [1, 2, -1]
    assert not any("deletedInput" in r for r in present["decisions"])
    source.unlink()
    report = plan()
    assert report["factory"]["status"] == "speculative" and report["syntaxMisses"] == 0
    assert report["changed"] == ["src/a.ts"]
    rows = report["decisions"]
    assert [(r["distance"], r["reason"], r["run"]) for r in rows] == [
        (1, "mandatory", True), (2, "mandatory", True), (-1, "predicted-skip", False),
    ], rows
    assert [r.get("deletedInput") for r in rows] == ["src/a.ts", "src/a.ts", None]
    assert report["selected"] == 2 and plan()["decisions"] == rows
    render(report)
    for changed in [{"deletedInput": "src/unrelated.ts"}, {"distance": -1},
                    {"run": False, "reason": "predicted-skip"}, {"deletedInput": None}]:
        bad = deepcopy(report)
        bad["decisions"][0].update(changed)
        render(bad, code=2)
    # Restore the deleted module with different contents. No stale syntax is read.
    (src / "a.ts").write_text("export const value = 2")
    restored = plan()
    assert restored["syntaxMisses"] == 1 and restored["selected"] == 0
    assert all("deletedInput" not in row for row in restored["decisions"])
    render(restored)

# Missing data files remain addressable by path. Their contents, including
# non-UTF-8 bytes, are never inputs to syntax parsing or module resolution.
with TemporaryDirectory(prefix="opencode-refs-") as temp:
    repo = Path(temp)
    home = repo / ".git" / "home"
    git("init", "--quiet", "--template=")
    home.mkdir()
    git("config", "user.name", "Fixture")
    git("config", "user.email", "ci@example.invalid")
    for folder in ("pkg", "sibling"):
        root = repo / folder
        (root / "src").mkdir(parents=True)
        (root / "package.json").write_text('{"scripts":{"test":"bun test"}}')
        (root / "src/a.test.ts").write_text("Bun.file('./flag.bin')")
    src = repo / "pkg/src"
    (src / "b.test.ts").write_text("import './helper'")
    (src / "helper.ts").write_text("new URL('../flag.bin', import.meta.url)")
    (src / "c.test.ts").write_text("import 'flag.bin'")
    fixture = repo / "pkg/flag.bin"
    fixture.write_bytes(bytes([0xff, 0]))
    git("add", ".")
    git("commit", "-qm", "base")
    fixture.write_bytes(bytes([0xfe, 0]))
    git("commit", "-qam", "edit binary fixture")
    args = ("--at-ms", "1798784243054")
    changed = run(*args)
    rows = changed["decisions"]
    assert [r["distance"] for r in rows] == [1, 2, -1, -1], rows
    # Two identically spelled reads share syntax, never the package root.
    assert changed["syntaxMisses"] == 4 and changed["syntaxHits"] == 1
    assert [r["run"] for r in rows] == [True, False, False, False], rows
    # A v3 reader used unqualified strings for both imports and file reads.
    # Its source hashes still match, so versioning must trigger a cold parse.
    cache = repo / ".git/smithers-ci/predictive/bun-imports-blood-v1.json"
    index = json.loads(cache.read_bytes())
    old = {digest: [value.lstrip("\0") for value in edges]
           for digest, edges in index["imports"].items()}
    cache.write_text(json.dumps({"version": 3, "imports": old}))
    rebuilt = run(*args)
    assert rebuilt["syntaxMisses"] == 4 and rebuilt["decisions"] == rows
    fixture.unlink()
    deleted = run(*args)
    assert deleted["changed"] == ["pkg/flag.bin"]
    assert deleted["syntaxMisses"] == 0 and deleted["decisions"] == rows
    assert not any("deletedInput" in row for row in rows)
    render(deleted)
    fixture.write_bytes(bytes([0xff, 0]))
    other = repo / "sibling/flag.bin"
    other.write_bytes(bytes([0]))
    moved = run(*args)
    assert moved["syntaxMisses"] == 0 and moved["changed"] == ["sibling/flag.bin"]
    assert [r["distance"] for r in moved["decisions"]] == [-1, -1, -1, 1]
print("OpenCode selector passed preview, filters, cache, false green, failure, mandatory, deletion, literal fixtures, kill switch and invalid requests.")
