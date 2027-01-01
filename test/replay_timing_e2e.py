"""Run the installed replay timing command without loading any repository."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
fixtures = root / "packages/ci/report/test"
binary = Path(sys.argv[1]).resolve(strict=True)
private = "REPLAY-INPUT-ONLY"
calls = 0


def invoke(*args, data=b"", status=0):
    global calls
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    done = subprocess.run([binary, "replay", *args], input=body, capture_output=True, timeout=20)
    calls += 1
    assert private.encode() not in done.stdout + done.stderr
    assert done.returncode == status, (args, done.returncode, done.stderr[:110])
    if status:
        assert not done.stdout and done.stderr
        return
    assert done.stdout and not done.stderr
    return done.stdout.decode()


def evaluate(report):
    return json.loads(invoke("timing", data=report))


for args in [("--help",), ("timing", "-h")]:
    assert "replay timing" in invoke(*args)
full = json.loads((fixtures / "timing_reuse.json").read_bytes())
full["repository"] = private
full["extension"] = {"text": private, "unknown": None}
snapshot = evaluate(full)
advice = snapshot["recommendation"]
assert advice["decision"] == "trial"
assert [advice[k] for k in ["wallSavedMs", "workSavedMs", "cpuSavedMs"]] == [5000, 40000, -10000]
assert snapshot["observed"] == snapshot["timing"]["sample"]
assert snapshot["observed"]["commits"] == 3
assert abs(snapshot["timing"]["speed"] - 10 / 9) < 1e-10
summary = invoke("timing", "--text", data=full)
for key in snapshot["timing"]["guidance"] + snapshot["targetCounts"]:
    assert key in summary
assert "Keep every required check enabled." in summary

partial = json.loads((fixtures / "timing_partial.json").read_bytes())
view = evaluate(partial)
assert view["observed"]["commits"] == 1 and view["timing"]["sample"] is None
assert "speed" not in view["timing"] and all("ratio" not in m for m in view["timing"]["modes"])
assert view["recommendation"]["decision"] == "insufficient-evidence"
text = invoke("timing", "--text", data=partial)
for message in view["timing"]["guidance"] + view["timing"]["limits"]:
    assert message in text

# Totals can agree when individual commits have incomparable counts.
offset = deepcopy(full)
offset["commits"][0]["normal"]["counts"]["ran"] -= 1
offset["commits"][1]["normal"]["counts"]["ran"] += 1
changed = evaluate(offset)
assert changed["timing"]["sample"] is None
assert changed["recommendation"]["decision"] == "insufficient-evidence"
assert "different target counts" in changed["recommendation"]["reason"]
assert changed["targetCounts"] == snapshot["targetCounts"]

# A one-target difference can round away beyond the exact integer range.
large = deepcopy(full)
for case in large["commits"]:
    case["baseline"]["counts"].update(hit=1, ran=9007199254740991)
    case["normal"]["counts"].update(hit=2, ran=9007199254740991)
invoke("timing", data=large, status=2)

# Ignore advice on the input and recompute it from measurements.
supplied = dict(full, recommendation=dict(decision="no-change", reason=private, next=private))
assert evaluate(supplied) == snapshot
for malformed in [b"", b"\xff", b"{}", b'{"version":1,"version":1}', b"[" * 66 + b"]" * 66,
                  {"version": "bad", "repository": private}, dict(full, commits=None),
                  b" " * (8 * 1024 * 1024 + 1)]:
    invoke("timing", data=malformed, status=2)
for args in [(), ("timing", "--run"), ("timing", "--text", "--text")]:
    invoke(*args, data=full, status=2)
print(f"Replay timing passed {calls} invocations with full, partial and offsetting counts")
