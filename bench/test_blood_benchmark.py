"""Check the benchmark contract and refit the public dataset in the installed native CLI."""

import hashlib
import json
from pathlib import Path
import sys
import unittest

from blood_benchmark import VARIANTS, compare, paired, per_commit, run
from blood_history import choose, is_test
from blood_matrix import COLUMNS, edits, inference, matrix
from blood_prepare import partition

ROOT = Path(__file__).resolve().parent / "blood"
COMMAND = [Path(sys.argv.pop(1)).resolve()] if len(sys.argv) == 2 else None


class Benchmark(unittest.TestCase):
    def test_split_ignores_empty_groups_and_outcomes(self):
        groups = [dict(reverse=dict(count=n)) for n in [3, 0, 5, 1, 0, 2]]
        self.assertEqual(partition(groups), 3)
        with self.assertRaises(ValueError):
            partition(groups[:3])

    def test_paths_require_a_test_word(self):
        self.assertFalse(is_test("shortest.blood"))
        self.assertTrue(is_test("shortest_tests.blood"))
        self.assertTrue(is_test("tests/cases.blood"))

    def test_forward_selects_shared_unchanged_tests(self):
        before = {"tests.blood": 'test "x" { assert true }\ntest "y" { assert false }'}
        after = {"tests.blood": before["tests.blood"].replace("false", "true")}
        listed = {"choices": [dict(name="p." + name, path="tests.blood") for name in ("x", "y")]}
        self.assertEqual(choose("r", listed, before, after, ["tests.blood"], True), [("tests.blood", "p.x")])

    def test_predictions_ignore_the_trial_and_test_diff(self):
        before = {"src.blood": "pub fn foo() -> bool { true }", "tests.blood": 'test "a" { assert foo() }'}
        after = {"src.blood": "pub fn foo() -> bool { false }"}
        history = [dict(symbol="p:p.foo", kind="Branch", block=1), dict(symbol="q:p.foo", kind="Call")]
        trace = dict(
            target="tests.blood#p.a",
            engine="vm",
            steps=17,
            truncated=False,
            passed=True,
            stop="Complete",
            history=history,
        )
        row = dict(file="tests.blood", name="p.a", distance=1, trace=trace, y=1)

        def extract(trial):
            return next(matrix("p", before, trial, ["src.blood"], [row]))

        x = extract(after)
        self.assertEqual(len(x), 18)
        self.assertEqual(x[:2], [1, 0.5])
        self.assertEqual(x[5:7], [1, 1])
        self.assertEqual(x[-4:], [0.5, 1, 0.5, 1])
        row["y"] = 0
        self.assertEqual(x, extract({**after, "tests.blood": "irrelevant"}))
        model = dict(schema="smithers.blood.model.v1", objective="regression", weights=[0] * 19)
        manifest = {"package.blood": 'Package { name: "p" caps: [] }'}
        change = dict(files=["src.blood"], candidates=[dict(target=trace["target"], graphDistance=1)])
        evidence = dict(schema="smithers.blood.v1", change=change, traces=[trace])
        request = inference(model, {**before, **manifest}, {**after, **manifest}, evidence)
        self.assertEqual(request, {**model, "rows": [x]})
        with self.assertRaises(ValueError):
            inference(model, {**before, **manifest}, {**before, **manifest}, evidence)
        row["trace"]["target"] = "other"
        with self.assertRaises(ValueError):
            extract(after)
        ambiguous = {**before, "other.blood": before["src.blood"]}
        self.assertFalse(edits(ambiguous, after, ["src.blood"])[0])

    def test_improvement_is_positive_for_lower_loss_and_higher_first_hit(self):
        groups = [dict(count=2, failed=1), dict(count=1, failed=0)]
        rows = [dict(y=y) for y in [0, 1, 0]]
        r = paired(groups, rows, [0.5] * 3, [0, 1, 0])
        self.assertEqual(r["improvement"]["brier"], 0.25)
        self.assertEqual(r["improvement"]["firstHit"], 0.5)
        self.assertGreater(r["improvement"]["logLoss"], 0)
        self.assertEqual(r["interval95"]["brier"], [0.25, 0.25])
        with self.assertRaises(ValueError):
            per_commit(groups, rows, [0, 1])
        with self.assertRaises(ValueError):
            compare([1], [float("nan")])

    @unittest.skipUnless(COMMAND, "supply the installed CLI to verify the trained models")
    def test_refit(self):
        data = (ROOT / "dataset.json").read_bytes()
        report = json.loads((ROOT / "report.json").read_text())
        manifest = json.loads((ROOT / "manifest.json").read_text())
        self.assertEqual(manifest["columns"], COLUMNS)
        self.assertEqual(manifest["datasetSha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(report["datasetSha256"], manifest["datasetSha256"])
        fit = run(COMMAND, "fit", json.loads(data))
        for k in VARIANTS:
            request = json.loads((ROOT / (k + ".json")).read_text())
            compare(request["weights"], fit[k]["weights"])
            compare(run(COMMAND, "infer", request)["probabilities"], fit[k]["probabilities"][:1])
            for metric in ("brier", "logLoss"):
                compare([report["blood"][k][metric]], [fit[k][metric]])


if __name__ == "__main__":
    unittest.main()
