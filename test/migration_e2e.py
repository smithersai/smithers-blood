"""Black-box checks for both native command names, away from a workspace."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]
guide = (repo / "packages/smthrs/README.md").read_text()
payload = guide.split("```json\n", 1)[1].split("\n```", 1)[0].encode()
project = json.loads(payload)
notice = """smthrs 1.0 is a migration notice, not a runtime.
Smithers 1.0 ships as @smthrs/* packages. Plan a 0.x upgrade with `npx smthrs@next migrate`.
For a new project, run `npm install @smthrs/flows@next @smthrs/cli@next`.
Migration guide: https://smithers.sh/migration/1.0
"""
checks = 0


def execute(binary, *args, data=b"", code=0):
    global checks
    result = subprocess.run([binary, *args], cwd=empty, input=data, capture_output=True, timeout=12,
                            env={"HOME": str(empty), "PATH": str(empty)})
    assert result.returncode == code, (args, result.returncode, result.stderr[:150])
    assert not (result.stdout if code else result.stderr), args
    checks += 1
    return (result.stderr if code else result.stdout).decode()


def verify(binary):
    plan = ("migrate", "--plan")
    assert execute(binary, "migrate", "--notice", code=1) == notice
    assert "--plan" in execute(binary, "migrate", "--help")
    report = execute(binary, *plan, data=payload)
    assert execute(binary, *plan, data=payload) == report
    decoded = json.loads(report)
    assert decoded["mode"] == "plan" and decoded["exitCode"] == 0 and decoded["generatedAt"] == project["generatedAt"]
    assert decoded["tool"]["name"] == "@smthrs/migrate"
    units = {unit["id"]: unit["status"] for unit in decoded["units"]}
    assert units["workflow:review"] == "blocked"
    assert decoded["unsupported"][0]["construct"] == "Task"
    markdown = execute(binary, *plan, "--markdown", data=payload)
    assert "workflow:review" in markdown and "blocked" in markdown
    for date in ("2028-02-29T23:59:59.123Z", "2000-02-29T00:00:00Z"):
        doc = json.dumps(dict(project, generatedAt=date)).encode()
        assert json.loads(execute(binary, *plan, data=doc))["generatedAt"] == date
    for args in ((), ("--apply",), ("--plan", "--apply"), ("--markdown",), ("--plan", "--markdown", "file")):
        assert "usage" in execute(binary, "migrate", *args, code=2)
    for data in (b"", b"\xff", b"{}\n{}", payload[:-1] + br',"\u0072oot":"/demo"}',
                 payload.replace(b'"path":', br'"\u0070ath":"a", "path":', 1),
                 payload.replace(b'"/demo"', br'"\ud800"'), payload + b" " * (2 * 1024 * 1024)):
        execute(binary, *plan, data=data, code=2)
    for invalid in [
        {"files": [{"path": "../private"}]}, {"files": [{"path": "a"}, {"path": "a"}]}, {"files": [{"path": "p", "unknown": 1}]},
        {"files": [{"path": "a", "unreadable": True, "contents": "DO_NOT_PRINT"}]},
        {"files": [{"path": str(i)} for i in range(4097)]}, {"reportDir": ".git/hooks"},
        {"reportDir": ".smithers/flows"}, {"flowsDir": "../private"}, {"root": "relative"},
        {"apply": True}, {"generatedAt": "1900-02-29T00:00:00Z"}, {"generatedAt": "2025-12-31T23:59:60Z"},
        {"generatedAt": "2024-02-29T00:00:00+01:00"}, {"generatedAt": "2027-00-31T00:00:00Z"},
        {"generatedAt": "2027-13-31T00:00:00Z"}, {"generatedAt": "2027-01-01T24:00:00Z"},
        {"generatedAt": "2027-01-01T23:60:00Z"}, {"generatedAt": "2027-01-01T00:00:00\n"},
    ]:
        rejected = execute(binary, *plan, data=json.dumps({**project, **invalid}).encode(), code=2)
        assert "DO_NOT_PRINT" not in rejected
    return report, markdown, execute(binary, "--help"), execute(binary, "bad-option", code=2)


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    empty = root / "home"
    empty.mkdir()
    primary = Path(sys.argv[1]).resolve()
    alias = root / "smthrs"
    os.symlink(primary, alias)
    assert verify(primary) == verify(alias)
    assert not list(empty.iterdir())

print(f"Verified {checks} offline invocations, identical migration reports and a clean working directory.")
