"""Exercise the offline viewer generator with a real run, log and optional local inspection."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

GENERATOR = Path(__file__).resolve().parents[1] / "examples/opencode/generate.py"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("run", type=Path)
parser.add_argument("--log", type=Path)
parser.add_argument("--factory", type=Path)
parser.add_argument("--inventory", type=Path)
args = parser.parse_args()
recorded = json.loads(args.run.read_text())
log = args.log or args.run.with_suffix(".log")


def embedded(page, element):
    pattern = rf'<script type="application/json" id="{element}">(.*?)</script>'
    return json.loads(re.search(pattern, page, re.S).group(1))


with TemporaryDirectory(prefix="offline-report-") as scratch:
    root = Path(scratch)

    def generate(run, factory=None, error=None, replays=None, inventory=None):
        source = root / "run.json"
        target = root / "report.html"
        target.unlink(missing_ok=True)
        source.write_text(json.dumps(run))
        command = [sys.executable, str(GENERATOR), str(source), str(target), "--log", str(log)]
        if factory is not None:
            snapshot = root / "factory.json"
            snapshot.write_text(json.dumps(factory))
            command.extend(["--factory", str(snapshot)])
        if inventory is not None:
            inspection = root / "inventory.json"
            inspection.write_text(json.dumps(inventory))
            command.extend(["--inventory", str(inspection)])
        if replays is not None:
            history = root / "replays.json"
            history.write_text(json.dumps(replays))
            command.extend(["--replays", str(history)])
        result = subprocess.run(command, capture_output=True, text=True, timeout=20)
        if error:
            assert result.returncode != 0 and error in result.stderr and not target.exists(), result.stderr
            return
        assert result.returncode == 0, result.stderr
        page = target.read_text()
        assert embedded(page, "plan") == recorded
        assert not re.search(r"@@[A-Z_]+@@|(?:src|href)=[\"']https?://", page)
        return page

    assert embedded(generate(recorded), "factory-data") is None
    observations = {"commit": recorded["commit"], "runs": [
        {"label": "Original", "state": "passed", "passed": 210, "skipped": 7, "failed": 0, "timeouts": 0},
        {"label": "<interrupted>", "state": "interrupted", "passed": None, "skipped": None, "failed": None, "timeouts": 7}
    ]}
    replay = generate(recorded, replays=observations)
    assert "1 interrupted · 7 ShellTool timeouts" in replay and "&lt;interrupted&gt;" in replay
    assert "<interrupted>" not in replay and "Test totals unavailable" in replay
    observations["runs"][0]["passed"] = 1
    generate(recorded, error="match the recorded Bun log", replays=observations)
    observations["commit"] = "other"
    generate(recorded, error="must refer to", replays=observations)
    invalid = deepcopy(recorded)
    next(d for d in invalid["decisions"] if d["reason"] == "flagged")["score"] = 0
    generate(invalid, error="Recorded reason is inconsistent")
    if args.factory:
        factory = json.loads(args.factory.read_text())
        page = generate(recorded, factory)
        view = embedded(page, "factory-data")
        # Required, blocked, excluded, unknown, distinct current remedies.
        total, held, excluded, unknown, distinct = {
            "Original inspection": (280, 1, 0, 0, None),
            "Workflow conditions": (177, 144, 61, 78, None),
            "Setup and dependencies": (177, 144, 61, 78, 61),
            "Literal matrices": (348, 315, 99, 86, 77),
            "Workflow preparation": (346, 313, 99, 85, 75),
        }[view["profile"]]
        original = view["profile"] == "Original inspection"
        matrix = view["profile"] in ("Literal matrices", "Workflow preparation")
        current = not original and factory["status"]["phase"] == "blocked"
        if current:
            assert factory["status"]["blockers"] == factory["revision"]["blockers"]
            remedies = {b["message"]: b["remedy"] for b in factory["status"]["blockers"]}
            assert len(remedies) == distinct
            assert all(c["remedy"] == remedies[c["reason"]] for c in view["checks"] if c["status"] == "blocked")
        assert all(("remedy" in c) == (current and c["status"] == "blocked") for c in view["checks"])
        assert len(view["checks"]) == total
        assert view["excluded"] == []
        assert [c["id"] for c in view["checks"]] == [c["id"] for c in factory["checks"]]
        assert sum(c["status"] == "blocked" for c in view["checks"]) == held
        assert "reproduceCmd" not in view and all("output" not in c for c in view["checks"])

        for key in ("missing", "duplicate", "sequence", "subject", "first-page", "last-page", "cursor", "evidence", "blocker", "line", "safe", "proof", "remedy", "phase", "code"):
            stale = deepcopy(factory)
            if key == "missing":
                stale["checks"].pop()
            elif key == "duplicate":
                stale["checks"][-1] = stale["checks"][0]
            elif key == "sequence":
                stale["status"]["seq"] += 1
            elif key == "subject":
                stale["revision"]["oid"] = recorded["base"]
            elif key == "first-page":
                stale["revision"]["checks"]["items"][0]["job"] = "other"
            elif key == "last-page":
                stale["checks"][-1]["source"] = "unrelated"
            elif key == "cursor":
                stale["revision"]["checks"]["next"] = None
            elif key == "safe":
                stale["status"]["safeHead"] = recorded["commit"]
            elif key == "proof":
                stale["revision"]["proof"] = "external"
            elif key in ("remedy", "code"):
                stale["revision"]["blockers"][0][key] = "other"
                if current:
                    stale["status"]["blockers"][0][key] = "other"
            elif key == "phase":
                stale["status"]["phase"] = "live" if stale["status"]["phase"] == "blocked" else "blocked"
            elif key == "blocker":
                stale["revision"]["blockers"][0]["message"] = "other"
            elif key == "evidence":
                stale["checks"][-1]["evidence"] = "fresh"
            else:
                stale["status"]["blockers"] = [] if original else [{"code": "different"}]
            generate(recorded, stale, error="ValueError")

        if args.inventory:
            inventory = json.loads(args.inventory.read_text())
            detailed = embedded(generate(recorded, factory, inventory=inventory), "factory-data")
            assert len(detailed["excluded"]) == excluded
            assert all(r["condition"] == "no" and r["conditionProof"] for r in detailed["excluded"])
            required = detailed["checks"]
            assert sum(r["condition"] == "unknown" for r in required) == unknown
            assert not {r["id"] for r in detailed["excluded"]} & {r["id"] for r in required}
            assert detailed["inspection"] == inventory["inspectionDigest"]
            entries = {r["id"]: r for r in [*required, *detailed["excluded"]]}
            assert len(entries) == len(inventory["current"]) == total + excluded
            for row in inventory["current"]:
                rendered = entries[row["obligation"]]
                for key in ("matrix", "condition", "conditionProof", "event", "step", "machine"):
                    assert rendered[key] == row[key]
                assert (rendered["status"] == "excluded") == (row["condition"] == "no")
            if view["profile"] == "Workflow preparation":
                assert not any("unsupported_action:actions/download-artifact" in (r["blocker"] or "")
                               for r in inventory["current"])
                assert all(r["blocker"] is None for r in inventory["current"] if r["condition"] == "no")
                stale = deepcopy(inventory)
                next(r for r in stale["current"] if r["condition"] == "no")["blocker"] = "stale"
                generate(recorded, factory, error="does not match", inventory=stale)
            if matrix:
                # Preserve individual cells even for otherwise identical jobs.
                cells = {}
                for row in entries.values():
                    cells.setdefault((row["source"], row["job"]), set()).add(row["matrix"])
                assert sum(len(values) > 1 for values in cells.values()) == 6
            for key in ("commit", "platform", "inspectionDigest", "conditionProof", "obligation", "matrix"):
                stale = deepcopy(inventory)
                if key in stale:
                    stale[key] = "mismatch"
                else:
                    stale["current"][0][key] = None
                generate(recorded, factory, error="does not match", inventory=stale)
            generate(recorded, inventory=inventory, error="requires --factory")
        payload = "</script><span>untrusted</span>"
        factory["status"]["line"] = payload
        page = generate(recorded, factory)
        assert payload not in page and embedded(page, "factory-data")["line"] == payload
print("Verified the offline report and rejection of inconsistent evidence.")
