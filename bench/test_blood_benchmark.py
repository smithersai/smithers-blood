"""Check the benchmark contract and refit the public dataset in the installed native CLI."""

import hashlib
import itertools
import math
import json
from pathlib import Path
import sys
import unittest

from blood_benchmark import VARIANTS, compare, paired, per_commit, run
from blood_comparison import augment, matrices
from blood_history import choose, is_test
from blood_matrix import COLUMNS, DESTINATIONS, TAIL, WHOLE, edits, inference, matrix, scale
from blood_prepare import partition
from blood_rank import design, first, summarize
from blood_relevance import RANKING, block, changed_terms, relevance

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
        ranked = dict(model, featureSet=RANKING, weights=[0] * 19)
        request = inference(ranked, before, after, evidence)
        (features,) = request["rows"]
        self.assertEqual(features[9:], [1, 0.75, 1, 1, 0.5, 0.5, 0.666666667, 0.666666667, 0.5])
        plain = dict(ranked, weights=[0] * 10)
        inputs = dict(schema=evidence["schema"], change=change)
        static = inference(plain, before, after, inputs)
        self.assertEqual(static["rows"], [features[:9] + [0] * 9])
        after["tests.blood"] = 'test "unrelated" { assert false }'
        row["y"] = 1
        self.assertEqual(next(relevance(*args)), features)
        trace["events"] += 1
        with self.assertRaises(ValueError):
            inference(ranked, before, after, evidence)
        self.assertEqual(inference(plain, before, after, evidence), static)
        with self.assertRaises(ValueError):
            next(matrix(*args, WHOLE))
        with self.assertRaises(ValueError):
            next(matrix(*args, "unknown"))
        with self.assertRaises(ValueError):
            list(augment([dict(x=tail, y=1)], [], WHOLE))

    def test_test_block_and_edited_words_ignore_unrelated_context(self):
        code = ' if ok { f("}") } // }\n f(r##""${}"##) '
        name = 'test "regex {m,}" '
        self.assertEqual(block(name + "{" + code + "}" + "\nfn helper() { wrong() }"), (name, code))
        with self.assertRaises(ValueError):
            block(name + "{")
        before = {"a": r'fn same() { consume("foo\r") } // while'}
        after = {"a": r'fn same() { consume("foo\n") } // if'}
        wanted = {r"\r", r"\n"}
        self.assertEqual(changed_terms(before, after, ["a"]), (wanted, wanted))

    def test_first_hit_and_reciprocal_rank_match_exhaustive_tie_breaks(self):
        self.assertIsNone(first([0, 0], [0.5, 0.1]))
        for size in range(1, 7):
            for failed in range(1, size + 1):
                for offset in (0, 2):
                    counts = [1] * failed + [0] * (size - failed)
                    scores = [1] * offset + [0.25] * size
                    result = first([0] * offset + counts, scores)
                    ranks = [offset + 1 + a.index(1) for a in itertools.permutations(counts)]
                    self.assertEqual(result["hit"], ranks.count(1) / len(ranks))
                    self.assertAlmostEqual(result["reciprocal"], sum(1 / i for i in ranks) / len(ranks))
                    self.assertEqual((result["earliest"], result["latest"]), (min(ranks), max(ranks)))
        self.assertEqual(first([0, 1], [0.5, 0.5 - 1e-13])["hit"], 0.5)

    @unittest.skipUnless(COMMAND, "supply the installed CLI to verify ranking")
    def test_ranking(self):
        designs, dev, groups, _, digest = design(ROOT)
        report = json.loads((ROOT / "rankingReport.json").read_text())
        self.assertEqual(report["rankingSha256"], digest)
        self.assertEqual(len(report["misses"]), 8)
        for miss in report["misses"].values():
            for key in ("oldDevelopment", "newDevelopment"):
                arm = miss[key]
                a, b = arm["passing"], arm["failing"]
                self.assertAlmostEqual(
                    sum(arm["failureMinusPassLogit"].values()), math.log(b * (1 - a) / (a * (1 - b)))
                )
        self.assertEqual(sum(g["count"] for g in groups), 85)
        self.assertEqual(sum(g["failed"] > 0 for g in groups), 9)
        self.assertEqual(sum(g["failed"] for g in groups), 24)
        self.assertEqual(sum(g["count"] for g in dev), 110)
        self.assertEqual(sum(designs["scoped"]["rankGroups"]), 410)
        for name, data in designs.items():
            fitted = run(COMMAND, "fit", data)
            for key, suffix in (("staticOnly", "Static"), ("withTraces", "Full")):
                predictions = fitted[key]["probabilities"]
                actual, _ = summarize(
                    dev if name.endswith("Development") else groups, data["test"], predictions
                )
                for language in ("blood", "typescriptVibe"):
                    expected = report[language][name + suffix]
                    for metric, value in actual.items():
                        compare([value], [expected[metric]])
                if name == "scoped":
                    path = "rankedStatic.json" if key == "staticOnly" else "ranked.json"
                    model = json.loads((ROOT / path).read_text())
                    self.assertEqual(model["featureSet"], RANKING)
                    compare(model["weights"], fitted[key]["weights"])
                    compare(run(COMMAND, "infer", model)["probabilities"], predictions[:1])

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
