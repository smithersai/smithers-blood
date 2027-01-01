"""Check the benchmark contract and refit the public dataset in the installed native CLI."""

import hashlib
import json
from pathlib import Path
import sys
import unittest

from blood_benchmark import VARIANTS, compare, paired, per_commit, run
from blood_comparison import augment, matrices
from blood_history import choose, is_test
from blood_matrix import COLUMNS, DESTINATIONS, TAIL, WHOLE, edits, inference, matrix, scale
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

    def test_complete_counts_and_destination_control(self):
        before = {"src.blood": "fn edit() -> bool { true }", "tests.blood": 'test "t" { assert edit() }'}
        after = {"src.blood": "fn edit() -> bool { false }"}
        history = [dict(symbol="p:t", kind="Return", block=-1)]
        trace = dict(
            target="tests.blood#t",
            engine="vm",
            steps=8,
            events=8,
            truncated=True,
            passed=True,
            stop="Complete",
            history=history,
        )
        row = dict(file="tests.blood", name="t", distance=1, trace=trace)
        args = ("p", before, after, ["src.blood"], [row])
        tail = next(matrix(*args))
        with self.assertRaises(ValueError):
            next(matrix(*args, WHOLE))
        trace["coverage"] = [
            dict(id=0, symbol="p:t", calls=1, events=2, edges=[]),
            dict(
                id=1,
                symbol="p:edit",
                calls=1,
                events=6,
                edges=[
                    dict(source=0, target=1, hits=1),
                    dict(source=2, target=1, hits=2),
                    dict(source=2, target=3, hits=0),
                ],
            ),
            dict(id=2, symbol="p:never", calls=0, events=0, edges=[]),
        ]
        whole, dest = (next(matrix(*args, mode)) for mode in (WHOLE, DESTINATIONS))
        self.assertEqual(next(matrix(*args, TAIL)), tail)
        self.assertEqual(whole[:10], tail[:10])
        self.assertEqual(
            whole[10:14], [0, round(scale(2, 64), 9), round(scale(2, 128), 9), round(scale(2, 128), 9)]
        )
        self.assertEqual(dest[13], round(scale(1, 128), 9))
        self.assertEqual(whole[-4:], [3 / 8, 1, 6 / 8, 1])
        self.assertEqual(tail[-4:], [0] * 4)
        counts = [whole[10:] + [dest[13]]]
        for mode, vector in [(WHOLE, whole), (DESTINATIONS, dest)]:
            (restored,) = augment([dict(x=tail, y=1)], counts, mode)
            self.assertEqual(restored, dict(x=vector, y=1))
        before["package.blood"] = after["package.blood"] = 'Package { name: "p" caps: [] }'
        change = dict(files=["src.blood"], candidates=[dict(target=trace["target"], graphDistance=1)])
        evidence = dict(schema="smithers.blood.v1", change=change, traces=[trace])
        model = dict(schema="smithers.blood.model.v1", featureSet=WHOLE)
        self.assertEqual(inference(model, before, after, evidence)["rows"], [whole])
        trace["events"] += 1
        with self.assertRaises(ValueError):
            next(matrix(*args, WHOLE))
        with self.assertRaises(ValueError):
            next(matrix(*args, "unknown"))
        with self.assertRaises(ValueError):
            list(augment([dict(x=tail, y=1)], [], WHOLE))

    @unittest.skipUnless(COMMAND, "supply the installed CLI to verify the whole-run model")
    def test_whole_refit(self):
        info, data, _, digest = matrices(ROOT)
        report = json.loads((ROOT / "comparison.json").read_text())
        self.assertEqual(report["coverageSha256"], digest)
        self.assertEqual(report["datasetSha256"], info["datasetSha256"])
        for mode, inputs in data.items():
            result = run(COMMAND, "fit", inputs)
            for prop in ("brier", "logLoss"):
                for key, arm in (("staticOnly", "staticOnly"), ("withTraces", mode)):
                    compare([result[key][prop]], [report["blood"][arm][prop]])
            if mode == WHOLE:
                model = json.loads((ROOT / "wholeRun.json").read_text())
                self.assertEqual(model["featureSet"], WHOLE)
                compare(model["weights"], result["withTraces"]["weights"])
                compare(
                    run(COMMAND, "infer", model)["probabilities"], result["withTraces"]["probabilities"][:1]
                )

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
