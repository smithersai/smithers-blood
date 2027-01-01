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
args = parser.parse_args()
recorded = json.loads(args.run.read_text())
log = args.log or args.run.with_suffix(".log")


def embedded(page, element):
    pattern = rf'<script type="application/json" id="{element}">(.*?)</script>'
    return json.loads(re.search(pattern, page, re.S).group(1))


with TemporaryDirectory(prefix="offline-report-") as scratch:
    root = Path(scratch)

    def generate(run, factory=None, error=None):
        source = root / "run.json"
        target = root / "report.html"
        target.unlink(missing_ok=True)
        source.write_text(json.dumps(run))
        command = [sys.executable, str(GENERATOR), str(source), str(target), "--log", str(log)]
        if factory is not None:
            snapshot = root / "factory.json"
            snapshot.write_text(json.dumps(factory))
            command.extend(["--factory", str(snapshot)])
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
    invalid = deepcopy(recorded)
    next(d for d in invalid["decisions"] if d["reason"] == "flagged")["score"] = 0
    generate(invalid, error="Recorded reason is inconsistent")
    if args.factory:
        factory = json.loads(args.factory.read_text())
        page = generate(recorded, factory)
        view = embedded(page, "factory-data")
        assert len(view["checks"]) == 280
        assert [c["id"] for c in view["checks"]] == [c["id"] for c in factory["checks"]]
        assert sum(c["status"] == "blocked" for c in view["checks"]) == 1
        assert "reproduceCmd" not in view and all("output" not in c for c in view["checks"])

        for key in ("missing", "duplicate", "sequence", "subject", "first-page", "evidence", "blocker"):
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
            elif key == "evidence":
                stale["checks"][-1]["evidence"] = "fresh"
            else:
                stale["status"]["blockers"][0]["code"] = "different"
            generate(recorded, stale, error="ValueError")

        payload = "</script><span>untrusted</span>"
        factory["status"]["blockers"][0]["message"] = payload
        page = generate(recorded, factory)
        assert payload not in page and embedded(page, "factory-data")["message"] == payload
print("Verified the offline report and rejection of inconsistent evidence.")
