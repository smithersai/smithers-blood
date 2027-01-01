"""Verify the installed Code Mode tools on an OpenCode Blood suite."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def example():
    candidates = []
    decisions = []
    for name, distance, score in [("fast/δ", 1, 0.78), ("independent", -1, 0.13)]:
        target = "src/example_tests.blood#ai." + name
        candidates.append({
            "target": target, "project": ".", "rule": "blood:test", "graphDistance": distance,
            "testCount": 1, "mandatory": False,
            "impact": {"directInputMatch": False, "importReachable": distance >= 0,
                       "importDistance": distance, "conservativeSelection": False, "hasOpenImport": False},
        })
        decisions.append({"target": target, "mandatory": False, "decision": "run", "probability": score})
    return {
        "decisions": decisions, "classifier": "structural-prior",
        "opencode": {"packageRoot": "packages/ai-blood", "sourceFiles": 2, "base": "b" * 40,
                     "safeHead": None, "native": None},
        "evidence": {"schema": "smithers.blood.v1", "definitions": ["not forwarded"],
                     "change": {"commit": "a" * 40, "files": ["src/example.blood"], "candidates": candidates}},
    }


def main(binary, runtime, *actual):
    binary = str(Path(binary).resolve(strict=True))
    runtime = Path(runtime).resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        plan = Path(temp) / "plan.json"
        calls = 0

        def query(program, expected=0, extra=()):
            nonlocal calls
            calls += 1
            result = subprocess.run([binary, "codemode", "--report", plan, "--runtime", runtime, "--code", program, *extra],
                                    cwd=temp, timeout=15, text=True, capture_output=True)
            assert result.returncode == expected, (result.returncode, result.stderr[:300], result.stdout[:200])
            if expected == 2:
                assert not result.stdout and "Expected a CI plan" in result.stderr
                return
            response = json.loads(result.stdout)
            assert response["ok"] == (expected == 0) and "not forwarded" not in result.stdout
            return response.get("value")

        def verify(source):
            plan.write_text(json.dumps(source))
            project = source["opencode"]
            native = project["native"]
            change = source["evidence"]["change"]
            count = len(source["decisions"])
            summary = dict(commit=change["commit"], base=project["base"], total=count,
                           packageRoot=project["packageRoot"], sourceFiles=project["sourceFiles"])
            for name in ("executed", "passed", "failed"):
                summary[name] = None if native is None else native[name]
            assert query("return await tools.ci.summary({})") == summary
            expected = []
            by_target = {c["target"]: c for c in change["candidates"]}
            for row in source["decisions"]:
                key = row["target"]
                d = by_target[key]["graphDistance"]
                status = "unrun" if native is None else "failed" if key in native["failures"] else "passed"
                reason = ("full-package" if project["base"] is None else "edited" if d == 0 else
                          "reachable" if d > 0 else "conservative" if row["mandatory"] else "retained")
                expected.append(dict(target=key, score=row["probability"], mandatory=row["mandatory"],
                                     status=status, distance=d, reason=reason))
            for i in range(0, count, 50):
                answer = query(f"const page = await tools.ci.tests({{offset:{i}}}); "
                               "return [page,await tools.ci.test({target:page[0].target})]")
                assert answer == [expected[i:i+50], expected[i]], i
            assert query(f"return await tools.ci.tests({{offset:{count}}})") == []
            print("Matched", count, "ranked tests with", summary["executed"], "executed")

        source = example()
        verify(source)
        assert query('return await tools.ci.test({target:"absent"})') is None
        for bad in ("selected({})", "excluded({})", "explain({file:'x'})", "tests({limit:101})",
                    "tests({offset:-1})", "test({target:123})"):
            query("return await tools.ci." + bad, 1)
        query("return 1", 2, ("--include-excluded",))
        source["opencode"]["native"] = dict(executed=2, passed=1, failed=1,
                                            failures=[source["decisions"][0]["target"]])
        verify(source)
        source["opencode"]["native"]["failed"] = 0
        plan.write_text(json.dumps(source))
        query("return 1", 2)
        for report in actual:
            verify(json.loads(Path(report).read_bytes()))
        print("Verified", calls, "provider and host outcomes")


if __name__ == "__main__":
    main(*sys.argv[1:])
