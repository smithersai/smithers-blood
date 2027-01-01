"""Exercise a two-hop change, an unaffected sibling and a real VM assertion."""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

cli = Path(sys.argv[1]).resolve()


def run(root, *args, status=0):
    result = subprocess.run(
        [cli, "predict", "blood", *args], cwd=root, capture_output=True,
        text=True, timeout=180,
    )
    assert result.returncode == status, (result.returncode, result.stderr)
    if status == 2:
        assert not result.stdout
        return
    report = json.loads(result.stdout)
    assert report["classifier"] == "structural-prior"
    assert all(row["decision"] == "run" for row in report["decisions"])
    return report


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    src = root / "src"
    src.mkdir()
    (root / "package.blood").write_text('Package { name: "fixture" }\n')
    (src / "limit.blood").write_text(
        "pub fn clamp(n: u64) -> u64 ensures { r => r <= 10 } {\n"
        "    if n > 10 { return 10 }\n"
        "    n\n"
        "}\n"
    )
    (src / "counter.blood").write_text("pub fn bump(mut n: u64) { n = clamp(n) + 1 }\n")
    tests = src / "tests.blood"
    tests.write_text(
        'test "clamped" {\n'
        "    let n: u64 = 4\n"
        "    bump(mut n)\n"
        "    assert(n == 5)\n"
        "    n = 12\n"
        "    bump(mut n)\n"
        "    assert(n == 11)\n"
        "}\n"
        'test "unrelated" { assert(6u64 * 7 == 42) }\n'
    )
    first = run(root, "collect", "demo", "100", "--trace", "clamped", "--", "src/limit.blood")
    evidence = first["evidence"]
    assert evidence["schema"] == "smithers.blood.v1"
    assert [row["graphDistance"] for row in evidence["change"]["candidates"]] == [2, -1]
    assert [row["target"] for row in first["decisions"]] == ["src/tests.blood#clamped", "src/tests.blood#unrelated"]
    assert math.isclose(first["decisions"][0]["probability"], 0.8640488096860843, abs_tol=1e-12)
    trace, = evidence["traces"]
    assert trace["passed"] and not trace["truncated"]
    calls = [e["symbol"] for e in trace["history"] if e["kind"] == "Call"]
    assert calls.count("fixture:clamp") == 2
    assert any(e["kind"] == "Branch" and e["block"] >= 0 for e in trace["history"])
    assert any(d["ensures"] for d in evidence["definitions"])

    (root / "prior.json").write_text(json.dumps(first))
    at = str(first["completedAt"] + 1)
    prior = ("--baseline", "prior.json", "--", "src/limit.blood")
    run(root, "collect", "demo", at, *prior, status=2)
    second = run(root, "collect", "next", at, *prior)
    assert second["evidence"]["traces"] == []
    assert second["evidence"]["change"]["candidates"][0]["impact"]["symbolOverlapRatio"] == 0.5
    assert math.isclose(second["decisions"][0]["probability"], 0.9502319704543605, abs_tol=1e-12)
    assert second["decisions"][1] == first["decisions"][1]

    fallback = run(root, "collect", "other", at, "--", "package.blood")
    assert all(row["mandatory"] for row in fallback["decisions"])
    run(root, "collect", "bad", at, "--trace", "unknown", "--", status=2)
    tests.write_text(tests.read_text().replace("n == 11", "n == 12"))
    failed = run(root, "collect", "red", at, "--trace", "clamped", "--", "src/tests.blood", status=1)
    assert not failed["evidence"]["traces"][0]["passed"]
    assert "assert(" not in json.dumps(failed)
    print("Blood evidence and cold-start scores verified")
