"""Exercise a built CLI and an explicitly installed Anomaly provider."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main(binary, runtime, reference=None):
    binary = str(Path(binary).resolve())
    runtime = Path(runtime).resolve()
    with tempfile.TemporaryDirectory() as folder:
        plan = Path(folder) / "report.json"
        plan.write_text(json.dumps({
            "commit": "new", "base": "old", "selected": 1, "total": 2,
            "decisions": [
                {"file": "a.test.ts", "project": ".", "reason": "edited", "distance": 0, "score": 1, "run": True},
                {"file": "b.test.ts", "project": ".", "reason": "predicted-skip", "distance": -1, "score": 0, "run": False},
            ],
        }), encoding="utf-8")

        checks = 0

        def run(code, expected, directory=runtime, *, include=False):
            nonlocal checks
            checks += 1
            args = [binary, "codemode", "--report", plan, "--runtime", directory, "--code", code]
            if include:
                args.append("--include-excluded")
            result = subprocess.run(
                args,
                cwd=folder, capture_output=True, text=True, timeout=15, check=False,
            )
            if result.returncode != expected:
                raise RuntimeError((code, result.returncode, result.stderr, result.stdout[:250]))
            if expected == 2:
                if result.stdout:
                    raise RuntimeError("Unexpected guest result after provider failure")
                return
            payload = json.loads(result.stdout)
            if payload["ok"] != (expected == 0):
                raise RuntimeError(payload)
            return payload

        reply = run("return [await tools.ci.summary({}), await tools.ci.selected({})]", 0)
        summary, rows = reply["value"]
        if summary != {"commit": "new", "base": "old", "selected": 1, "total": 2}:
            raise RuntimeError(summary)
        if [row["file"] for row in rows] != ["a.test.ts"]:
            raise RuntimeError(rows)
        if [call["name"] for call in reply["toolCalls"]] != ["ci.summary", "ci.selected"]:
            raise RuntimeError(reply)
        first, second = json.loads(plan.read_text())["decisions"]
        explain = 'return await tools.ci.explain({file:"b.test.ts"})'
        if run(explain, 0)["value"] is not None:
            raise RuntimeError("Default lookup revealed a skipped file")
        if run(explain, 0, include=True)["value"] != second:
            raise RuntimeError("Expected the exact recorded exclusion")
        reply = run('return [await tools.ci.explain({file:"a.test.ts"}), await tools.ci.explain({file:"missing"})]', 0)
        if reply["value"] != [first, None]:
            raise RuntimeError(reply)
        if run("return await tools.ci.excluded({})", 1)["error"]["kind"] != "UnknownTool":
            raise RuntimeError("Hidden exclusions must not be advertised")
        for source, expected in [
            ("return process.pid", "ExecutionFailure"),
            ("return await tools.ci.selected({limit:101})", "InvalidToolInput"),
            ("for(let i=0;i<33;i++) await tools.ci.summary({})", "ToolCallLimitExceeded"),
            ("while(true) {}", "TimeoutExceeded"),
        ]:
            failure = run(source, 1)
            if failure["error"]["kind"] != expected:
                raise RuntimeError(failure)
        run("return 1", 2, Path(folder) / "missing")
        for source in [
            "return await tools.ci.explain({})",
            "return await tools.ci.explain({file: 1})",
            "return await tools.ci.excluded({limit:0})",
            "return await tools.ci.excluded({limit:101})",
            "return await tools.ci.excluded({offset:-1})",
            "return await tools.ci.excluded({offset:0.5})",
            "return await tools.ci.excluded({offset:9007199254740992})",
        ]:
            failure = run(source, 1, include=True)
            if failure["error"]["kind"] != "InvalidToolInput":
                raise RuntimeError(failure)

        # Match the injected Blood cases, including exact Unicode and newlines.
        rows = [
            dict(second, file="pkg/e\u0301.test.ts", project="pkg", score=0.1),
            dict(first, file="pkg/edited.ts", project="pkg", score=0.3),
            dict(second, file="pkg/雪\n🙂.ts", project="pkg", score=0.2, distance=2),
            dict(first, file="pkg/required.ts", project="pkg", distance=-1, score=0.1, reason="mandatory"),
            dict(first, file="flagged.ts", distance=2, score=0.8, reason="flagged"),
        ]
        plan.write_text(json.dumps({"commit": "new", "base": "old", "selected": 3, "total": 5,
                                    "decisions": rows, "include_excluded": True, "excluded": [first]}))
        if run("return await tools.ci.explain({file:'pkg/é.test.ts'})", 0, include=True)["value"] is not None:
            raise RuntimeError("File matching must not normalize paths")
        for include in (False, True):
            query = "return await tools.ci.explain({file:'pkg/edited.ts'})"
            if run(query, 0, include=include)["value"] != rows[1]:
                raise RuntimeError("Enabling exclusions changed an existing decision")
        page = run("return await tools.ci.excluded({offset:1,limit:1})", 0, include=True)
        if page["value"] != [projection(rows[2])] or page["toolCalls"][0]["name"] != "ci.excluded":
            raise RuntimeError(page)
        verify_rows(run, rows)
        plan.write_text(json.dumps({"commit": "new", "base": "old", "selected": 0, "total": 0, "decisions": []}))
        if run("return await tools.ci.excluded({})", 0, include=True)["value"] != []:
            raise RuntimeError("Authorized empty reports must have an empty page")

        if reference is not None:
            # Copy only the test plan into this temporary directory.
            plan.write_bytes(Path(reference).read_bytes())
            verify_rows(run, json.loads(plan.read_text(encoding="utf-8"))["decisions"])
        print(f"Code Mode passed {checks} provider checks")


def projection(row):
    return {k: row[k] for k in ("file", "project", "distance", "score", "reason")}


def verify_rows(run, rows):
    # Stay below the tool-call and output limits. Verify a decision on
    # every page without interpolating any report data into guest code.
    for tool, selected in (("selected", True), ("excluded", False)):
        expected = [row for row in rows if row["run"] == selected]
        for offset in range(0, len(expected), 100):
            reply = run(
                f"const page = await tools.ci.{tool}({{offset:{offset},limit:100}}); "
                "return [page,await tools.ci.explain({file:page[0].file})]",
                0, include=True,
            )
            page, explanation = reply["value"]
            if page != [projection(row) for row in expected[offset:offset + 100]]:
                raise RuntimeError(f"{tool} page mismatch at offset {offset}")
            if explanation != dict(projection(expected[offset]), run=selected):
                raise RuntimeError(f"{tool} lookup mismatch at offset {offset}")
        if run(f"return await tools.ci.{tool}({{offset:{len(expected)}}})", 0, include=True)["value"] != []:
            raise RuntimeError("Expected an empty end page")


if __name__ == "__main__":
    main(*sys.argv[1:])
