"""Join scoped Bun audits to a full run in fresh processes with no repo access."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


CLI = Path(sys.argv[1]).resolve(strict=True)
A = "packages/red"
B = "packages/blue"
AT = 1798784243054


def check(repo):
    def git(*args):
        subprocess.run(["git", *args], cwd=repo, check=True, timeout=20)

    git("init", "--quiet")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "ci@example.invalid")
    for directory in [A, B]:
        project = repo / directory
        project.mkdir(parents=True)
        (project / "package.json").write_text('{"scripts":{"test":"bun test --only-failures"}}')
        for name in ["a", "雪"]:
            (project / (name + ".test.ts")).write_text(
                'import { test, expect } from "bun:test"; test("check", () => expect(1).toBe(1))\n')
    git("add", ".")
    git("commit", "-qm", "base")
    edited = repo / A / "a.test.ts"
    edited.write_text(edited.read_text() + "// changed\n")
    git("add", ".")
    git("commit", "-qm", "edit")
    home = repo / ".git/home"
    home.mkdir()

    def run(scope, audit=False):
        cmd = [CLI, "opencode", "--base", "HEAD^", "--targets", scope, "--threshold", "1",
               "--at-ms", str(AT), "--run"]
        if audit:
            cmd.append("--audit")
        done = subprocess.run(cmd, cwd=repo, text=True, capture_output=True, timeout=30,
                              env={"HOME": str(home), "PATH": os.environ["PATH"]})
        assert not done.returncode, (done.stderr, done.stdout[:500])
        return json.loads(done.stdout)

    def observe(*reports, code=3, render=False):
        title = "Test <script>fail()</script> & 雪"
        args = [CLI, "opencode", "coverage"]
        if render:
            args += ["render", "--pr", "77775", "--title", title]
        raw = "\r\n\n".join(json.dumps(r, ensure_ascii=False) if isinstance(r, dict) else r for r in reports)
        done = subprocess.run(args, input=raw, text=True, capture_output=True, cwd=home, timeout=30,
                              env={"PATH": "/absent", "HOME": str(home)})
        assert done.returncode == code, (code, done.returncode, done.stderr, done.stdout[:160])
        if code == 2:
            assert done.stderr and not done.stdout and "private sentinel" not in done.stderr
            return
        assert "private sentinel" not in done.stdout and not done.stderr
        if render:
            assert "default-src 'none'" in done.stdout and title not in done.stdout
            data = done.stdout.split('<script id="data" type="application/json">')[1].split("</script>")[0]
            assert not set(data) & set("<>&")
            view = json.loads(data)
            assert view["labels"] == {"pr": "77775", "title": title}
            doc = view["coverage"]
        else:
            doc = json.loads(done.stdout)
        assert doc["schema"] == "smithers.opencode.coverage.v1" and doc["safeHead"] is None
        assert doc["exitCode"] == code and doc["reports"] == len(reports)
        assert doc["total"] == doc["selected"] + doc["audited"] + doc["remaining"]
        for field in ["total", "selected", "audited", "remaining", "failedBatches"]:
            assert sum(p[field] for p in doc["projects"]) == doc[field]
        return doc

    first = run(A + "," + B)
    first["private"] = "private sentinel"
    red = run(A, True)
    blue = run(B, True)
    assert (first["total"], first["selected"]) == (4, 1)
    assert observe(first)["remaining"] == 3
    partial = observe(first, red)
    assert partial["remaining"] == 2 and partial["falseGreen"] is None
    repeat = observe(first, red, red)
    assert repeat["remaining"] == 2 and repeat["audited"] == 1
    assert next(p for p in repeat["projects"] if p["project"] == A)["auditRuns"] == 2
    full = observe(first, red, blue, code=0)
    assert full["falseGreen"] is False and full["remaining"] == 0
    assert observe(run(A + "," + B, True), code=0)["audited"] == 3
    failed = deepcopy(blue)
    failed["audit"]["batches"][0]["exitCode"] = 17
    failed["audit"]["failed"] = failed["falseGreen"] = True
    failed["exitCode"] = 1
    journal = observe(first, failed, blue, code=1)
    assert journal["falseGreen"] is True and journal["remaining"] == 1 and journal["failedBatches"] == 1
    assert journal["batches"][1]["report"] == 2 and journal["batches"][1]["exitCode"] == 17
    bad = deepcopy(red)
    bad["exitCode"] = 1
    bad["result"]["failed"] = True
    bad["result"]["batches"][0]["exitCode"] = 1
    del bad["falseGreen"]
    assert observe(first, failed, bad, code=1)["falseGreen"] is None
    for fragment in [dict(blue, base="0"*40), dict(blue, changed=[]), dict(blue, scoredAtMs=AT+1),
                     dict(blue, classifier="0"*64), dict(blue, threshold=0.99), dict(blue, scoredAtMs=None),
                     dict(blue, factory={"status": "dirty"}), first, dict(blue, runner="other"),
                     dict(blue, result=None), {"private": "private sentinel"}, "[]", "{"]:
        observe(first, fragment, code=2)
    for key, value in [("distance", 91), ("score", 0.98)]:
        altered = deepcopy(blue)
        altered["decisions"][0][key] = value
        observe(first, altered, code=2)
    short = deepcopy(blue)
    short["total"] -= 1
    excluded = short["decisions"].pop()["file"]
    short["audit"]["batches"][0]["files"].remove("." + excluded[len(B):])
    observe(first, short, code=2)
    observe(red, blue, code=2)
    observe(first, *([red] * 128), code=2)
    observe(first, json.dumps(blue).replace('"score":', '"score":0,"score":', 1), code=2)
    observe(code=2)
    assert observe(first, red, render=True) == partial
    assert observe(first, red, blue, render=True, code=0) == full
    assert observe(first, failed, blue, render=True, code=1) == journal
    observe(first, red, dict(blue, threshold=0.97), render=True, code=2)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="coverage-") as name:
        check(Path(name))
    print("ok: original plan, complete and repeated audits, persistent failure, incompatible evidence refused")
