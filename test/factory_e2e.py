"""Check the installed calibration command against independent Wilson and Brier oracles."""
import copy
from fractions import Fraction
import json
import math
import random
from pathlib import Path
from statistics import NormalDist
import subprocess
import sys

cli = Path(sys.argv[1]).resolve(strict=True)
for flag in ("--help", "-h"):
    help_result = subprocess.run([cli, "factory", "calibrate", flag], input=b"", capture_output=True, timeout=5)
    assert help_result.returncode == 0 and b"factory calibrate" in help_result.stdout and not help_result.stderr
Z = NormalDist().inv_cdf(0.95)
rng = random.Random(81017)


def run(case, error=None):
    raw = case if isinstance(case, bytes) else json.dumps(case, ensure_ascii=False).encode()
    p = subprocess.run([cli, "factory", "calibrate"], input=raw, capture_output=True, timeout=20)
    if error is not None:
        assert p.returncode == 2 and not p.stdout and error in p.stderr, (p.returncode, p.stderr, p.stdout[:200])
        return
    assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr)
    return json.loads(p.stdout)


def lower95(k, n):
    if not n:
        return 0.0
    # Equivalent Wilson score expression using counts instead of proportions.
    spread = Z * math.sqrt(Z * Z + 4 * k * (n - k) / n)
    return (2 * k + Z * Z - spread) / (2 * (n + Z * Z))


def threshold(changes, target):
    # Brute force count at every distinct threshold, independent of the
    # implementation's incremental sorted scan. Empty unit sets still count.
    by_id = {}
    for row in changes:
        peak = max(row["failedUnitRiskPpm"], default=-1)
        by_id[row["change"]] = min(peak, by_id.get(row["change"], peak))
    risks = list(by_id.values())
    return max((t for t in set(risks) if t > 0 and lower95(sum(r >= t for r in risks), len(risks)) >= target),
               default=0)


def skill(samples):
    # Compute the two mean squared errors directly as rational numbers.
    base = Fraction(sum(s["failed"] for s in samples), len(samples))
    baseline = sum((base - s["failed"]) ** 2 for s in samples)
    model = sum((Fraction(s["riskPpm"], 1_000_000) - s["failed"]) ** 2 for s in samples)
    return 1 - model / baseline if baseline else None


def corpus(risks, confidence=9900):
    return {
        "input": {
            "preferences": {"confidenceBps": confidence}, "stage": "unsafe", "psi": 0.25,
            "modelValid": True, "modelStale": False, "activeIncident": False, "killSwitch": False,
            "stratumCertified": True,
            "calibration": [{"riskPpm": 700_000, "failed": True}, {"riskPpm": 20_000, "failed": False}],
            "frontier": [{"change": f"change-{i}", "failedUnitRiskPpm": values} for i, values in enumerate(risks)],
        },
        "scores": [
            {"unit": unit, "rank": rank, "upperRiskPpm": risk}
            for unit, rank, risk in [("e\u0301", 1, 1), ("雪🙂", 0, 0), ("é", 1, 1_000_000), ("三\n行", 2, 4000)]
        ],
    }


first = run(corpus([[4000, 20]] * 267))
assert not first["verdict"]["omit"] and first["verdict"]["supportRequired"] == 268
every = ["雪🙂", "e\u0301", "é", "三\n行"]
assert first["selected"] == every
enough = corpus([[4000, 20]] * 268)
limited = run(enough)
assert limited["verdict"]["thresholdPpm"] == 4000
assert math.isclose(limited["verdict"]["brierSkill"], float(skill(enough["input"]["calibration"])))
assert limited["selected"] == ["雪🙂", "é", "三\n行"]
untrained = copy.deepcopy(enough)
del untrained["input"]["calibration"]
no_skill = run(untrained)
assert no_skill["selected"] == every and no_skill["verdict"]["brierSkill"] is None
assert no_skill["verdict"]["message"].endswith("(Brier skill: none)")
for ppm in (0, 100_000, 333_333, 1_000_000):
    samples = [{"riskPpm": ppm, "failed": i < 10} for i in range(100)]
    current = copy.deepcopy(enough)
    current["input"]["calibration"] = samples
    response = run(current)
    assert math.isclose(response["verdict"]["brierSkill"], float(skill(samples)), abs_tol=1e-14)
    assert not response["verdict"]["omit"] and response["selected"] == every

# A lower-ranked copy sets the peak. Empty evidence forces a miss. Neither
# can be discarded on account of where the row appears in the input.
repeated = copy.deepcopy(enough)
rows = repeated["input"]["frontier"]
rows.append({"change": "change-8", "failedUnitRiskPpm": [17, 21]})
conservative = run(repeated)
assert conservative["verdict"]["support"] == 268 and conservative["verdict"]["thresholdPpm"] == 21
rows.reverse()
assert run(repeated) == conservative
rows.append({"change": "change-8", "failedUnitRiskPpm": []})
assert run(repeated)["selected"] == every
rows.append({"change": "change-8", "failedUnitRiskPpm": [1_000_001]})
run(repeated, b"risks")
rows.reverse()
run(repeated, b"risks")

for change, reason in [
    ({"stage": "release", "killSwitch": True}, "release"),
    ({"preferences": {"confidenceBps": 10000}}, "full_by_preference"),
    ({"killSwitch": True, "modelValid": False}, "kill_switch"),
    ({"modelValid": False}, "invalid_model"), ({"modelStale": True}, "stale_model"),
    ({"activeIncident": True}, "active_incident"), ({"psi": 0.25001}, "drift"),
    ({"stratumCertified": False}, "uncertified_stratum"),
]:
    current = copy.deepcopy(enough)
    current["input"].update(change)
    response = run(current)
    assert response["verdict"]["reason"] == reason and response["verdict"]["thresholdPpm"] == 0
    assert not response["verdict"]["omit"] and response["selected"] == every

for i in range(24):
    bps = rng.randrange(9000, 10001)
    valid = corpus([[rng.choice((0, 50, 1000, 4000, 90000, 1_000_000))
                     for _ in range(rng.randrange(1, 4))] for _ in range(rng.randrange(20, 700))], bps)
    if i % 2:
        rows = valid["input"]["frontier"]
        rows.extend({"change": row["change"], "failedUnitRiskPpm": [rng.randrange(5000)]}
                    for row in rows[:20])
    expected = threshold(valid["input"]["frontier"], bps / 10000)
    result = run(valid)
    assert result["verdict"]["thresholdPpm"] == expected
    assert result["verdict"]["omit"] == (expected > 0)
    rng.shuffle(valid["input"]["frontier"])
    assert run(valid) == result

for bad in [b'{}', b'[]', b'null', b'\xff', b'{"input":{"stage":"unsafe","stage":"release"}}',
            b' ' * (8 * 1024 * 1024 + 1)]:
    run(bad, b"8 MiB")
raw = json.dumps(enough).encode()
run(raw.replace(b'"killSwitch": false', b'"killSwitch": true, "kill\\u0053witch": false'), b"UTF-8")
padded = run(raw.replace(b'"change-1"', b'"change-0"'))
assert padded["verdict"]["support"] == 267 and padded["selected"] == every
run(raw.replace(b'"change-1"', b'"  "'), b"nonempty ID")
run(raw.replace(b'"change-1"', b'"\\ud800"'), b"UTF-8")
run(raw.replace(b'9900', b'10001'), b"confidence")
run(raw.replace(b'[4000, 20]', b'[1000001, 20]'), b"risks")
enough["scores"].append(enough["scores"][0])
run(enough, b"one score")
print("Factory calibration matched 24 shuffled frontiers, distinct Wilson support, Brier skill, veto order and admission checks.")
