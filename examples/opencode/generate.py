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


def validate_snapshot(plan):
    if plan.get("commit") != MERGE or plan.get("base") != BASE:
        raise ValueError("Expected the OpenCode #77775 merge snapshot")
    if plan.get("changed") != [
        "packages/core/src/plugin/warming.ts",
        "packages/core/test/plugin/warming.test.ts",
        "packages/schema/src/config/warming.ts",
    ]:
        raise ValueError("Changed paths differ from the OpenCode #77775 merge")
    if type(plan.get("scoredAtMs")) is not int or plan["scoredAtMs"] != 1798784243054:
        raise ValueError("Expected the reference scoring time (--at-ms 1798784243054)")


def score_fingerprint(decisions):
    # The native viewer simulates other cutoffs using every score, including skips.
    # Allow platform math drift within the same 12-decimal rounding bin. Hash one
    # fixed-point ASCII value per decision in original order, without a trailing LF.
    scores = "\n".join(format(d["score"], ".12f") for d in decisions)
    return hashlib.sha256(scores.encode("ascii")).hexdigest()


def validate(plan):
    def check(ok, message):
        if not ok:
            raise ValueError(message)

    validate_snapshot(plan)
    check(plan["runner"] == "Bun" and not plan["disabled"], "Expected an enabled Bun selection")
    check(not plan.get("audit") and plan["exitCode"] == 0 and not plan["result"]["failed"],
          "Expected a successful selection without an audit")
    decisions = plan["decisions"]
    chosen = [d["file"] for d in decisions if d["run"]]
    check(len(decisions) == plan["total"] == 1320 and len(chosen) == plan["selected"] == 5,
          "Expected five selected files from 1,320 decisions")
    check(len({d["file"] for d in decisions}) == len(decisions), "Duplicate test file")
    check(all(type(d["run"]) is bool and type(d["distance"]) is int and -1 <= d["distance"] <= 6
              and type(d["score"]) in (int, float) and math.isfinite(d["score"]) and 0 <= d["score"] <= 0.02 for d in decisions),
          "Unexpected graph distances or model scores for this snapshot")
    check(0 < plan["threshold"] < 0.02 and all(d["run"] == (d["reason"] != "predicted-skip") for d in decisions),
          "Invalid selection record")
    # The offline simulation must reproduce the recorded selection at the
    # original threshold. Compare the raw scores before any display rounding.
    for d in decisions:
        reason = ("edited" if d["distance"] == 0 else "mandatory" if d["reason"] == "mandatory"
                  else "flagged" if d["score"] >= plan["threshold"] else "predicted-skip")
        check(reason == d["reason"], "Recorded reason is inconsistent with the score and cutoff")
    seen = []
    for batch in plan["result"]["batches"]:
        check(batch["exitCode"] == 0, "One or more batches failed")
        seen.extend(str(Path(batch["project"]) / f) for f in batch["files"])
    check(sorted(chosen) == sorted(seen), "The executed files differ from the selection")
    # Ordered projection of the portable Smithers selector on merge #77775.
    rows = [[d[k] for k in ("file", "project", "distance", "reason", "run")] for d in decisions]
    encoded = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode()
    check(hashlib.sha256(encoded).hexdigest() == "0938c0ebda624c63a087f24af3b443e8dad34abbf254aac629f6bacc611a36ae",
          "Decisions differ from the Smithers reference run")
    check(plan["classifier"] == "208279e5412587ee746132a3d333c858caaf29f47d2c2570f0141b9cdb418cd8" and plan["threshold"] == 0.009109759700355323,
          "Expected the pinned classifier and reference cutoff")
    check(score_fingerprint(decisions) == "a65675756287240af1e1b9d258e74cd1c298ea7ad792e2a4dbc248a6fd171d5d",
          "Scores differ from the native #77775 reference run")
    # Each of the 1,270 pinned rounding bins held exactly one raw value.
    # Splitting a tie would add a new attainable cutoff in the viewer.
    check(len({d["score"] for d in decisions}) == 1270,
          "Score ties differ from the native #77775 reference run")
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


# This viewer replays one pinned merge. Counts alone cannot distinguish
# two page sets with the same size and different setup requirements.
SNAPSHOTS = {
    # SHA-256 over all sorted-key check objects in CLI order.
    # Value: name, required, blocked, excluded, matching inventory fingerprint.
    "3455b300900391f015a4a587caa98006fae9a43abe26782095699f480fa447ac": (
        "Original inspection", 280, 1, 0, None),
    "69c3ebf9c7044d8d3dd22a716310a9000186c66ee1d4ecd66ba624c3b775968c": (
        "Workflow conditions", 177, 144, 61, "e2869ef5dd95b14dae0c2a621f54d4bff866bbb78abcc7370e5467ebcfffd142"),
    "b4c4f5e20dfcd6bc50b3765b756411540d70a8a2d92b54f8be0f22fe5c6d7162": (
        "Setup and dependencies", 177, 144, 61, "56a0aeaceedc1721d19d5cfee9a129d3c2cfa3f2cc034103d7ed6753e0df4e3e"),
    "1c159ef487a1283057bf04b3ec0954287572fc97cdf7a83762e3c88fd277890b": (
        "Literal matrices", 348, 315, 99, "a3ad2af05e27e47da2ea85f33d6b01bc14743ae208b63d5c05a2deeb36b2d2b2"),
    "591e59381769f16c90a243e26c011287a34bedaf662771c238dfcd843fd6bb24": (
        "Workflow preparation", 346, 313, 99, "c489f1b294affc4bbf60b97def4b586caebd602fb45489ce0ac2b2983c32e2c5"),
}


# Old snapshots carried either a hosted requirement or revision-only issues.
# Pin both arrays together to prevent mixing pages and remedies across formats.
BLOCKERS = {
    "fb4e507db962241874923398a0eb70d36513c8488b2a011f1eedebb22c76a6c9": ("Original inspection", "blocked"),
    "6ca4357b5124f507d042dd5ab0be32f3cc12fbb9ffee8e83d35185396a8d4781": ("Workflow conditions", "live"),
    "cd1ccaebd2a0a7ff841b1ffa6da060209f4accddb45d432799b035b4494377ac": ("Setup and dependencies", "live"),
    "cce3548a489f5a3ab988c15b44e50c088a759508598528d3671b046388ba42a3": ("Setup and dependencies", "blocked"),
    "2d8da33d2dd3b42e7b373982f31874da21e781388c2ec1e3e6f0397a721a9912": ("Literal matrices", "blocked"),
    "6f912569b6c8e72bf4807dedae076d6447e60be926f389b5eb577b10c15a0920": ("Workflow preparation", "blocked"),
}


def fingerprint(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field in evidence")
    return result


def parse_plan(text):
    return validate(json.loads(text, object_pairs_hook=unique_object))


def enrich(view, path, expected, excluded_count):
    data = json.loads(path.read_text(), object_pairs_hook=unique_object)
    if not expected or fingerprint(data) != expected or data["commit"] != MERGE:
        raise ValueError("The inventory does not match the recorded Factory inspection")
    required = {row["id"]: row for row in view["checks"]}
    excluded = []
    for item in data["current"]:
        details = {k: item[k] for k in ("step", "event", "machine", "matrix", "condition", "conditionProof")}
        if item["condition"] == "no":
            if item["obligation"] in required or not item["conditionProof"]:
                raise ValueError("Expected a witnessed exclusion outside required checks")
            excluded.append(dict(details, id=item["obligation"], source=item["source"], job=item["job"],
                                 status="excluded", reason="Trigger" if item["step"] == "trigger" else "Condition"))
            continue
        row = required.pop(item["obligation"], None)
        if not row or row["job"] != item["job"] or row["source"] != item["source"] or (
                item["blocker"] or "Not run yet") != row["reason"]:
            raise ValueError("The workflow inventory and required checks disagree")
        row.update(details)
    if required or len(excluded) != excluded_count:
        raise ValueError("The workflow inventory is incomplete")
    view.update(excluded=excluded, inspection=data["inspectionDigest"], platform=data["platform"])


def parse_factory(path, inventory=None):
    """Project the local, pre-verification status and every inspect page."""
    snapshot = json.loads(path.read_text(), object_pairs_hook=unique_object)
    status, revision, checks = (snapshot[name] for name in ("status", "revision", "checks"))
    decision, page = revision["originalDecision"], revision["checks"]
    if not (status["unsafeHead"] == revision["oid"] == MERGE and status["sync"]["boundary"] == BASE
            and revision["parents"][0] == BASE and decision["stepId"] == revision["stepId"]
            and decision["epoch"] == revision["epoch"] == status["epoch"] == 0
            and page["asOf"] == status["seq"] == 5 and page["next"] == "o100" and page["items"] == checks[:100]):
        raise ValueError("Factory snapshot differs from the OpenCode #77775 revision or sequence")
    if not (status["github"]["state"] == "local" and status["safeHead"] is None
            and decision["kind"] == "abstained" and decision["reason"] == "blocked"
            and revision["verification"] == "not_requested" and revision["proof"] is None):
        raise ValueError("Expected local inspection before verification")
    profile = SNAPSHOTS.get(fingerprint(checks))
    if not profile:
        raise ValueError("Factory check pages differ from the pinned OpenCode #77775 records")
    name, total, held, excluded_count, expected_inventory = profile
    counts = revision["counts"]
    reasons = [row["reason"] for row in checks if row["status"] == "blocked"]
    issues = revision["blockers"]
    if BLOCKERS.get(fingerprint([status["blockers"], issues])) != (name, status["phase"]):
        raise ValueError("Factory blockers, guidance or phase differ from the recorded snapshot")
    current = expected_inventory is not None and status["phase"] == "blocked"
    messages = list(dict.fromkeys(reasons)) if current else reasons
    if not (len(checks) == counts["required"] == counts["incomplete"] == total
            and counts["passedFresh"] == counts["reused"] == counts["failed"] == 0
            and len(reasons) == held and messages[:100] == [b["message"] for b in issues]
            and all(b["code"] == "blocked_check" for b in issues)):
        raise ValueError("Inconsistent check totals or revision blockers")
    if expected_inventory is None:
        message = status["blockers"][0]["message"]
        remedy = status["blockers"][0]["remedy"]
    else:
        message = "The local line is blocked." if current else "The local line is synced. Verification has not started."
        remedy = "Review the blockers before scheduling these checks."
    fields = ("id", "job", "source", "unit", "status", "reason", "evidence")
    view = {
        "repo": status["repo"], "line": status["line"], "oid": revision["oid"], "seq": status["seq"],
        "step": revision["stepId"], "decision": decision["id"], "at": decision["at"], "profile": name,
        "message": message, "remedy": remedy, "excluded": [],
        "checks": [{key: row[key] for key in fields} for row in checks],
    }
    if current:
        guidance = {b["message"]: b["remedy"] for b in issues}
        for row in view["checks"]:
            if row["status"] == "blocked":
                row["remedy"] = guidance[row["reason"]]
    if inventory:
        enrich(view, inventory, expected_inventory, excluded_count)
    return view


def replay_disclosure(path, log):
    """Render independent Bun observations without mutating the recorded plan."""
    if path is None:
        return {"REPLAY_HIDDEN": "hidden", "REPLAY_SUMMARY": "", "REPLAY_ROWS": ""}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get("commit") != MERGE:
        raise ValueError("Repeat runs must refer to the OpenCode #77775 merge")
    runs = data.get("runs")
    if not isinstance(runs, list) or not runs:
        raise ValueError("Expected a recorded run followed by repeat observations")

    states = {"passed": "Passed", "failed": "Failed", "interrupted": "Interrupted", "running": "Running at capture"}
    fields = ("passed", "skipped", "failed")
    rows, labels = [], set()
    for index, run in enumerate(runs):
        if not isinstance(run, dict) or not isinstance(run.get("state"), str) or run["state"] not in states:
            raise ValueError("Invalid repeat run state")
        state, label = run["state"], run.get("label")
        if not isinstance(label, str) or not label.strip() or not label.isprintable() or label.strip() in labels:
            raise ValueError("Expected distinct, nonempty run labels")
        labels.add(label.strip())
        for field in (*fields, "timeouts"):
            value = run.get(field)
            if field not in run or (value is not None and (type(value) is not int or value < 0)):
                raise ValueError("Expected nonnegative run counts or null")
        if state == "passed" and (run["failed"] or run["timeouts"]):
            raise ValueError("A passing run cannot report failures or timeouts")
        if index == 0 and (state != "passed" or run["timeouts"] != 0
                           or [run[key] for key in fields] != log["counts"][:3]):
            raise ValueError("The first replay record must match the recorded Bun log")
        totals = [f"{run[key]:,} {key}" for key in fields if run[key] is not None]
        summary = " · ".join(totals) or "Test totals unavailable"
        timeouts = run["timeouts"]
        context = run.get("context", "")
        if not isinstance(context, str) or (context and not context.isprintable()):
            raise ValueError("Expected plain text for a repeat run context")
        if timeouts:
            summary += f" · {timeouts:,} ShellTool timeout" + ("s" if timeouts != 1 else "")
        if context:
            summary += " · " + context
        rows.append(f'<li><b>{html.escape(label)}</b><span class="replay-{state}">{states[state]}</span>'
                    f'<span>{html.escape(summary)}</span></li>')

    repeats = runs[1:]
    outcomes = []
    for state, name in states.items():
        n = sum(run["state"] == state for run in repeats)
        if n:
            outcomes.append(f"{n} {name.lower()}")
    timeouts = sum(run["timeouts"] or 0 for run in repeats)
    if timeouts:
        outcomes.append(f"{timeouts:,} ShellTool timeout" + ("s" if timeouts != 1 else ""))
    return {"REPLAY_HIDDEN": "", "REPLAY_SUMMARY": " · ".join(outcomes) or "No repeats recorded",
            "REPLAY_ROWS": "".join(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--factory", type=Path,
                        help="Optional local status, revision and all checks from the same #77775 inspection")
    parser.add_argument("--inventory", type=Path, help="Optional matching native inspection with exclusion witnesses")
    parser.add_argument("--replays", type=Path,
                        help="Optional recorded run and later Bun observations for the same merge")
    args = parser.parse_args()
    if args.inventory and not args.factory:
        parser.error("--inventory requires --factory")
    factory = parse_factory(args.factory, args.inventory) if args.factory else None
    plan = parse_plan(args.input.read_text())
    log_path = args.log or args.input.with_suffix(".log")
    log = parse_log(log_path)
    def asset(name):
        raw = (DOCS / name).read_bytes()
        return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()
    def data(value):
        return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    parts = {
        **replay_disclosure(args.replays, log),
        "WORDMARK": asset("bloody-smithers.svg"), "MARK": asset("mark.svg"),
        "CUTOFF": (HERE / "cutoff.mjs").read_text(),
        "CSS": (HERE / "style.css").read_text(), "JS": (HERE / "viewer.js").read_text(),
        "FACTORY": data(factory),
        "FACTORY_JS": (HERE / "factory.js").read_text() if factory else "",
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
