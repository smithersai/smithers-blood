"""Installed predictive CLI. Optional JSONL cases come from the pinned TypeScript oracle."""
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

binary = Path(sys.argv[1]).resolve(strict=True)
calls = 0


def invoke(args, data=b"", code=0):
    global calls
    payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
    got = run([binary, "predictive", *args], input=payload, cwd=workspace, capture_output=True, timeout=20)
    calls += 1
    assert got.returncode == code, (calls, args, got.returncode, got.stderr[:128])
    assert b"SNAPSHOT_ONLY" not in got.stdout + got.stderr
    assert not list(Path(workspace).iterdir())
    if code:
        assert not got.stdout and got.stderr
    else:
        assert got.stdout and not got.stderr
    return got.stdout


def check(mode, payload, expected):
    result = json.loads(invoke([mode], payload))
    assert result == expected, (calls, mode, result, expected)
    for key in ("packages", "files"):
        if key in result:
            assert result["scope"] == key and result[key] and len(set(result[key])) == len(result[key])


all_checks, skip = {"scope": "all"}, {"scope": "skip"}
with TemporaryDirectory(prefix="check-scope-") as workspace:
    assert b"no tasks" in invoke(["--help"])
    for mode in ("packages", "files"):
        assert b"predictive" in invoke([mode, "-h"])
    source = "packages/lib/src/index.ts"
    other = "packages/cli/test/snow-雪.ts"
    manifests = {
        "package.json": '{"workspaces":["packages/*"]}',
        "packages/lib/package.json": '{"name":"lib","scripts":{"test":"touch SNAPSHOT_ONLY"}}',
        "packages/mid/package.json": '{"name":"mid","peerDependencies":{"lib":"workspace:*"}}',
        "packages/cli/package.json": '{"name":"cli","scripts":{"test":"ignored"},"dependencies":{"mid":"^1"}}',
        "packages/z/package.json": '{"name":"z","scripts":{"test":"ignored"}}',
    }
    packages = dict(files=manifests, script="test", changed=[source])
    files = dict(files=[source, other], changed=[other, source, other], include=["**/*.{ts,tsx}"],
                 invalidate=["scripts/build/**"])
    check("packages", packages, dict(scope="packages", packages=["cli", "lib"]))
    check("packages", dict(packages, changed=["packages/mid/removed.ts"]), dict(scope="packages", packages=["cli"]))
    check("packages", dict(packages, script="unknown"), skip)
    check("packages", dict(packages, files={**manifests, "packages/z/package.json": "bad"}), all_checks)
    check("packages", dict(packages, changed=["README.md"]), all_checks)
    check("files", files, dict(scope="files", files=[other, source]))
    check("files", dict(files, changed=[source], files=[]), all_checks)
    check("files", dict(files, exclude=["**"], changed=["scripts/build/rules.ts"]), all_checks)
    check("files", dict(files, changed=["src/" + "a" * 16384], include=["a" * 8250], exclude=["**"]), all_checks)
    for mode, req in [("packages", packages), ("files", files)]:
        check(mode, dict(req, changed=[]), skip)
        check(mode, dict(req, exclude=["**"]), skip)
        for path in ["yarn.lock", "packages/lib/tsconfig.ci.json", "scripts/JSConfig.json", "bun.lock",
                     "pkg/.npmrc", "libs/package.json", "../up", "/abs", "x//y", "a\\b", "x\x00z"]:
            check(mode, dict(req, changed=[path], exclude=["**"]), all_checks)
        for invalid in [dict(req, exclude=None), dict(req, changed=None), dict(req, unexpected="SNAPSHOT_ONLY"),
                        b'{"changed":[],"ch\\u0061nged":[]}', b"\xff", b"null", b" " * (8 * 1024 * 1024 + 1)]:
            invoke([mode], invalid, code=2)
    for args in [[], ["--run"], ["packages", "--run"], ["file"]]:
        invoke(args, code=2)
    print(f"Predictive CLI passed {calls} checks")
    if len(sys.argv) > 2:
        start = calls
        for raw in Path(sys.argv[2]).read_bytes().splitlines():
            case = json.loads(raw)
            check(case["mode"], case["input"], case["expected"])
        assert calls > start
        print(f"Matched {calls - start} additional pinned selections")
