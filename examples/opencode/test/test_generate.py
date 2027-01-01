"""Run from the repository root with python3 -m unittest discover -s examples/opencode/test.

Set SMITHERS_OPENCODE_REPORT to a local opencode-report.json from docs/opencode.md
to exercise the complete recorded plan without committing the 1,320-row capture.
"""
from collections import Counter
import math
import os
from pathlib import Path
import unittest

from examples.opencode import generate


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "commit": "025b02e3367c01a4de32f6bcf8242af75e1123e2",
            "base": "89dabb2182e3c1d0c6db460d43a7e27b9a978121",
            "changed": ["packages/core/src/plugin/warming.ts",
                        "packages/core/test/plugin/warming.test.ts",
                        "packages/schema/src/config/warming.ts"],
            "scoredAtMs": 1798784243054,
        }

    def test_documented_snapshot(self):
        generate.validate_snapshot(self.snapshot)

    def test_wrong_or_missing_inputs(self):
        for key, value in (("commit", self.snapshot["base"]), ("base", self.snapshot["commit"]),
                           ("changed", self.snapshot["changed"][:-1]), ("changed", ["other.ts"]),
                           ("scoredAtMs", 1798784243055), ("scoredAtMs", "1798784243054")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                generate.validate_snapshot({**self.snapshot, key: value})
        for key in self.snapshot:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                generate.validate_snapshot({k: v for k, v in self.snapshot.items() if k != key})

    def test_duplicate_score_is_ambiguous(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON field"):
            generate.parse_plan('{"decisions":[{"score":0.01,"score":0.02}]}')

    def test_score_order_and_precision(self):
        # First three native scores, rounded to 12 decimal places and joined by LF.
        rows = [{"score": value} for value in
                (0.002636466579323582, 0.002635432630619614, 0.002636834107479103)]
        expected = "a53215e37d2ca473d01fca243a0e466079ebd6d12b233bc14a53093f03d8a3f4"
        self.assertEqual(generate.score_fingerprint(rows), expected)
        rows[0]["score"] = math.nextafter(rows[0]["score"], 0)
        self.assertEqual(generate.score_fingerprint(rows), expected)
        self.assertNotEqual(generate.score_fingerprint(rows[::-1]), expected)
        rows[0]["score"] += 1e-12
        self.assertNotEqual(generate.score_fingerprint(rows), expected)


@unittest.skipUnless(os.getenv("SMITHERS_OPENCODE_REPORT"), "requires a local #77775 run")
class RecordedPlanTests(unittest.TestCase):
    def setUp(self):
        path = Path(os.environ["SMITHERS_OPENCODE_REPORT"])
        self.plan = generate.parse_plan(path.read_text())

    def test_recorded_and_repeated_run(self):
        self.plan["syntaxMisses"] += self.plan["syntaxHits"]
        self.plan.update(planningMs=10, syntaxHits=0)
        for row in self.plan["decisions"]:
            row["score"] = math.nextafter(row["score"], 0)
        generate.validate(self.plan)

    def test_changed_replay_inputs(self):
        for key, value in (("changed", []), ("scoredAtMs", self.plan["scoredAtMs"] + 1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                generate.validate({**self.plan, key: value})

    def test_omitted_score_still_below_recorded_cutoff(self):
        # This preserves all portable decision tuples but changes the next simulated cutoff.
        skipped = [r for r in self.plan["decisions"] if not r["run"]]
        highest = max(skipped, key=lambda r: r["score"])
        highest["score"] = (highest["score"] + self.plan["threshold"]) / 2
        self.assertLess(highest["score"], self.plan["threshold"])
        with self.assertRaisesRegex(ValueError, "Scores differ"):
            generate.validate(self.plan)

    def test_splitting_a_tie_within_one_rounding_bin(self):
        rows = self.plan["decisions"]
        counts = Counter(row["score"] for row in rows)
        tied = next(row for row in rows if counts[row["score"]] > 1)
        before = generate.score_fingerprint(rows)
        tied["score"] = math.nextafter(tied["score"], 0)
        self.assertEqual(generate.score_fingerprint(rows), before)
        with self.assertRaisesRegex(ValueError, "Score ties differ"):
            generate.validate(self.plan)

    def test_exchanged_scores_with_unchanged_decisions(self):
        left, right = self.plan["decisions"][:2]
        left["score"], right["score"] = right["score"], left["score"]
        with self.assertRaisesRegex(ValueError, "Scores differ"):
            generate.validate(self.plan)
