"""Compare the pinned Anomaly tools and journal replay with independent batch lookups."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def example():
    files = ["test/a.ts", "pkg/雪.ts", "pkg/line\nbreak.ts", "other/pending.ts"]
    decisions = [
        dict(file=file, project="." if i == 0 else file.split("/")[0],
             distance=0 if i == 0 else -1, run=i == 0, score=0.3,
             reason="edited" if i == 0 else "predicted-skip")
        for i, file in enumerate(files)
    ]
    return dict(schema="smithers.opencode.coverage.v1", commit="a" * 40, base="b" * 40,
                reports=3, total=4, selected=1, audited=2, remaining=1, failedBatches=1,
                falseGreen=True, selectionFailed=False, auditFailed=True, exitCode=1, safeHead=None,
                decisions=decisions, batches=[
                    dict(report=1, phase="selected", project=".", files=["./test/a.ts"], exitCode=0),
                    dict(report=2, phase="audit", project="pkg", files=["./雪.ts", "./line\nbreak.ts"], exitCode=17),
                    dict(report=3, phase="audit", project="pkg", files=["./line\nbreak.ts", "./雪.ts"], exitCode=0),
                ])


def expected(report, include):
    attempts = []
    lookup = {d["file"]: [] for d in report["decisions"] if d["run"] or include}
    for b in report["batches"]:
        if b["phase"] != "selected" and not include:
            continue
        result = {k: b[k] for k in ("report", "phase", "project", "exitCode")}
        result["batchSize"] = len(b["files"])
        attempts.append(result)
        for relative in b["files"]:
            key = relative[2:] if b["project"] == "." else b["project"] + relative[1:]
            lookup[key].append(result)
    return attempts, lookup


def main(cli, provider, *reports):
    binary = str(Path(cli).resolve(strict=True))
    runtime = str(Path(provider).resolve(strict=True))
    calls = 0
    with tempfile.TemporaryDirectory(prefix="code mode audit ") as temp:
        root = Path(temp)
        plan = root / "report.json"

        def run(args, code=0, data=None, offline=False):
            nonlocal calls
            calls += 1
            result = subprocess.run([binary, "codemode", *args], cwd=temp, capture_output=True,
                                    input=data, timeout=45, text=True,
                                    env={"PATH": str(root / "missing") if offline else os.environ["PATH"], "HOME": temp})
            assert result.returncode == code, (result.returncode, result.stderr[:250], result.stdout[:200])
            if code:
                assert not result.stdout and result.stderr.strip()
                return
            assert not result.stderr
            return json.loads(result.stdout)

        def query(program, include=False, code=0):
            flags = ["--include-excluded"] if include else []
            result = run(["--runtime", runtime, "--report", plan, "--code", program, *flags], code)
            if result is not None:
                assert result["ok"] and not result.get("truncated")
                return result["value"]

        def check(report, index):
            plan.write_text(json.dumps(report, ensure_ascii=False))
            selected, visible = expected(report, False)
            all_batches, lookup = expected(report, True)
            picked = next(iter(visible))
            files = [picked, "not-in-this-report.ts"]
            for pred in (lambda rows: not rows, lambda rows: any(row["exitCode"] for row in rows),
                         lambda rows: len(rows) > 1, lambda rows: bool(rows)):
                path = next((name for name, rows in lookup.items() if name not in visible and pred(rows)), None)
                if path and path not in files:
                    files.append(path)
            code = ("const rows = []; for (const file of " + json.dumps(files) +
                    ") rows.push(await tools.ci.history({file})); return rows")
            assert query(code) == [visible.get(name) for name in files]
            assert query(code, True) == [lookup.get(name) for name in files]
            page = "return await tools.ci.batches({limit:100})"
            assert query(page) == selected[:100]
            assert query(page, True) == all_batches[:100]
            assert query("return await tools.ci.batches({offset:1,limit:2})", True) == all_batches[1:3]
            journal = root / f"audit-{index}.db"
            cmd = ["chain", "--report", plan, "--journal", journal]
            hidden = next(name for name in lookup if name not in visible)
            requests = json.dumps([{"_tag": "Batches"}, {"_tag": "History", "file": picked},
                                   {"_tag": "History", "file": hidden}])
            first = run([*cmd, "--runtime", runtime], data=requests)
            assert first == {"_tag": "Done", "value": [selected[:50], visible[picked], None]}
            assert run([*cmd, "--replay-only"], data=requests, offline=True) == first

        sample = example()
        check(sample, 0)
        sample["batches"][1]["files"][0] = "./unknown"
        plan.write_text(json.dumps(sample))
        query("return 0", code=2)
        sample = example()
        sample["safeHead"] = sample["commit"]
        plan.write_text(json.dumps(sample))
        query("return 0", True, code=2)
        for index, filename in enumerate(reports, 1):
            check(json.loads(Path(filename).read_bytes()), index)
    print(f"{calls} audit CLI checks passed for {len(reports) + 1} reports")


if __name__ == "__main__":
    main(*sys.argv[1:])
