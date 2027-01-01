"""Check the Stage 7 Lean rows against compiled-in vectors and factory calibrate.

Usage from the workspace root:
    python3 packages/ci/factory/test/lifecycle_reference.py dist/smithers-ci
    python3 packages/ci/factory/test/lifecycle_reference.py dist/smithers-ci --upstream /path/to/packages/ci
"""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from subprocess import run


ROOT = Path(__file__).resolve().parents[2]
MODELS = {"entitlement": 192, "chain": 96, "lock": 36, "cachetriage": 32}
FIXTURE = "93913b27aa825fae8df6d90340c46b5ba7358011091bbf72a00ab00484a89413"
DRIVER = "31be54ace65dc1ddf8bca0f09072d0e926d48de707e1c890ac9fdfa281f3b192"


def load_rows(upstream):
    fixture = None
    if upstream:
        reference = upstream / "test/fixtures/lifecycle.json"
        driver = upstream / "test/stage7/Invariants.test.ts"
        assert sha256(reference.read_bytes()).hexdigest() == FIXTURE, "Lifecycle fixture changed"
        assert sha256(driver.read_bytes()).hexdigest() == DRIVER, "P40 enumeration changed"
        fixture = json.loads(reference.read_bytes())
    rows = {}
    for name, count in MODELS.items():
        path = ROOT / ("factory/src/lifecycle_entitlement_tests.blood" if name == "entitlement"
                       else "chain/src/derive_v4_lifecycle_tests.blood")
        values = re.findall(r'priv const lifecycle_' + name + r': str = "([0-9 ]+)"', path.read_text())
        assert len(values) == 1, name
        rows[name] = list(map(int, values[0].split(" ")))
        assert len(rows[name]) == count, (name, len(rows[name]))
        if fixture:
            assert rows[name] == list(map(int, " ".join(fixture[name]).split())), name
    if fixture:
        print(f"All {sum(MODELS.values())} rows match the pinned upstream fixture")
    return rows


def calibration_rows(binary, expected):
    false_true = [False, True]
    skilled = [dict(riskPpm=700000 if i < 10 else 20000, failed=i < 10) for i in range(100)]
    axes = [false_true, [0, 267, 268, 400], [100, 250, 251], false_true, false_true, [9900, 10000]]
    found = []
    for certified, support, psi, incident, release, confidence in product(*axes):
        frontier = [dict(change=f"f{i}", failedUnitRiskPpm=[5000, 2500]) for i in range(support)]
        case = dict(preferences=dict(confidenceBps=confidence), stage="release" if release else "unsafe",
                    frontier=frontier, psi=psi/1000, modelValid=True, modelStale=False, activeIncident=incident,
                    killSwitch=False, stratumCertified=certified, calibration=skilled)
        scores = [dict(unit="mandatory", upperRiskPpm=0, rank=0), dict(unit="below", upperRiskPpm=4999, rank=1),
                  dict(unit="at", upperRiskPpm=5000, rank=2)]
        done = run([binary, "factory", "calibrate"], input=json.dumps(dict(input=case, scores=scores)).encode(),
                   capture_output=True, timeout=20, check=True)
        assert not done.stderr
        row = json.loads(done.stdout)
        omission = expected[len(found)]
        assert row["verdict"]["omit"] is bool(omission), (len(found), row["verdict"])
        assert row["selected"] == (["mandatory", "at"] if omission else ["mandatory", "below", "at"])
        found.append(int(row["verdict"]["omit"]))
    assert found == expected and sum(found) == 4
    print("Matched all 192 calibration decisions and selections, including 4 permitted omissions")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--upstream", type=Path, help="Exact Stage 7 packages/ci tree")
    args = parser.parse_args()
    calibration_rows(args.binary.resolve(strict=True), load_rows(args.upstream)["entitlement"])
