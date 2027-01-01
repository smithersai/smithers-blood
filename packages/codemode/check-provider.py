"""Exercise a built CLI and an explicitly installed Anomaly provider."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main(binary, runtime):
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

        def run(code, expected, directory=runtime):
            result = subprocess.run(
                [binary, "codemode", "--report", plan, "--runtime", directory, "--code", code],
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
        print("Code Mode passed 6 provider checks")


if __name__ == "__main__":
    main(*sys.argv[1:])
