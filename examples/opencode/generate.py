#!/usr/bin/env python3
"""Build the standalone local OpenCode #77775 evidence viewer from a native run."""
import argparse
import base64
import hashlib
import html
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs"
MERGE = "025b02e3367c01a4de32f6bcf8242af75e1123e2"
BASE = "89dabb2182e3c1d0c6db460d43a7e27b9a978121"


def validate(plan):
    def check(ok, message):
        if not ok:
            raise ValueError(message)

    check(plan["commit"] == MERGE and plan["base"] == BASE, "Expected the OpenCode #77775 merge snapshot")
    check(plan["runner"] == "Bun" and not plan["disabled"], "Expected an enabled Bun selection")
    check(not plan.get("audit") and plan["exitCode"] == 0 and not plan["result"]["failed"],
          "Expected a successful selection without an audit")
    decisions = plan["decisions"]
    chosen = [d["file"] for d in decisions if d["run"]]
    check(len(decisions) == plan["total"] == 1320 and len(chosen) == plan["selected"] == 5,
          "Expected five selected files from 1,320 decisions")
    check(len({d["file"] for d in decisions}) == len(decisions), "Duplicate test file")
    check(all(type(d["run"]) is bool and isinstance(d["distance"], int) and -1 <= d["distance"] <= 6
              and math.isfinite(d["score"]) and 0 <= d["score"] <= 0.02 for d in decisions),
          "Unexpected graph distances or model scores for this snapshot")
    check(0 < plan["threshold"] < 0.02 and all(d["run"] == (d["reason"] != "predicted-skip") for d in decisions),
          "Invalid selection record")
    seen = []
    for batch in plan["result"]["batches"]:
        check(batch["exitCode"] == 0, "One or more batches failed")
        seen.extend(str(Path(batch["project"]) / f) for f in batch["files"])
    check(sorted(chosen) == sorted(seen), "The executed files differ from the selection")
    # Ordered projection of the portable Smithers selector on merge #77775.
    # Probabilities depend on the evaluation timestamp, decisions must agree.
    rows = [[d[k] for k in ("file", "project", "distance", "reason", "run")] for d in decisions]
    encoded = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode()
    check(hashlib.sha256(encoded).hexdigest() == "0938c0ebda624c63a087f24af3b443e8dad34abbf254aac629f6bacc611a36ae",
          "Decisions differ from the Smithers reference run")
    check(plan["classifier"] == "208279e5412587ee746132a3d333c858caaf29f47d2c2570f0141b9cdb418cd8" and plan["threshold"] == 0.009109759700355323,
          "Expected the pinned classifier and reference cutoff")
    heads = plan["factory"]["heads"]
    check(plan["factory"]["status"] == "speculative" and heads["safeHead"] is None and
          heads["unsafeHead"] == MERGE, "Expected a local speculative analysis")
    return plan


def parse_log(path):
    text = re.sub(r"\x1b\[[\d;]*m", "", path.read_text())
    def extract(pattern):
        match = re.search(pattern, text, re.M)
        if not match:
            raise ValueError(f"Missing Bun test evidence in {path}: {pattern}")
        return match.group(1)
    counts = [int(extract(r"^\s*([\d]+)\s+" + word)) for word in ("pass", "skip", "fail", r"expect\(\) calls")]
    if counts != [210, 7, 0, 874] or not re.search(r"Ran 217 tests across 5 files\.", text):
        raise ValueError("Expected 210 pass, 7 skip, 0 fail, 874 assertions across five files")
    return {"version": extract(r"bun test v([0-9.]+)"), "text": text.strip(), "counts": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    plan = validate(json.loads(args.input.read_text()))
    log_path = args.log or args.input.with_suffix(".log")
    log = parse_log(log_path)
    def asset(name):
        raw = (DOCS / name).read_bytes()
        return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()
    def data(value):
        return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    parts = {
        "WORDMARK": asset("bloody-smithers.svg"), "MARK": asset("mark.svg"),
        "CSS": (HERE / "style.css").read_text(), "JS": (HERE / "viewer.js").read_text(),
        "PLAN": data(plan), "LOG": data(log), "BUN": html.escape(log["version"]),
        "PLAN_TIME": f'{plan["planningMs"]/1000:.2f}',
        "RUN_TIME": f'{plan["result"]["elapsedMs"]/1000:.2f}',
    }
    source = (HERE / "report.html").read_text()
    source = re.sub(r"@@([A-Z_]+)@@", lambda match: parts[match[1]], source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source, encoding="utf-8")
    print(f"Verified {plan['total']:,} decisions and {plan['selected']} executed files. Wrote {args.output}")


if __name__ == "__main__":
    main()
