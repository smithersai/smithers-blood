"""Refit the static, tail and whole-run models in both languages on identical examples."""

import argparse
import hashlib
import json
from pathlib import Path

from blood_benchmark import compare, fit, paired, run, unseen_targets
from blood_matrix import DESTINATIONS, TAIL, WHOLE
from blood_prepare import OBJECTIVE
from blood_whole import EXTRA, frozen

LANGUAGES = ("typescriptVibe", "blood")


def augment(rows, counts, mode):
    if len(counts) != len(rows):
        raise ValueError("incomplete coverage")
    for r, extra in zip(rows, counts):
        if len(extra) != 9 or extra[0] != 0:
            raise ValueError("unexpected coverage columns")
        x = r["x"][:10] + extra[:8]
        if mode == DESTINATIONS:
            x[13] = extra[8]
        yield dict(x=x, y=r["y"])


def matrices(directory):
    info, data = frozen(directory)
    raw = (directory / "coverage.json").read_bytes()
    doc = json.loads(raw)
    if (
        doc["datasetSha256"] != info["datasetSha256"]
        or doc["manifestSha256"] != hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest()
        or doc["columns"] != EXTRA
    ):
        raise ValueError("coverage does not match design")
    inputs = {TAIL: data}
    audit = {TAIL: info["forwardTest"]}
    for mode in (WHOLE, DESTINATIONS):
        n = len(data["train"])
        inputs[mode] = dict(
            data,
            train=list(augment(data["train"], doc["reverse"][:n], mode)),
            test=list(augment(data["test"], doc["reverse"][n:], mode)),
        )
        audit[mode] = list(augment(info["forwardTest"], doc["forward"], mode))
    return info, inputs, audit, hashlib.sha256(raw).hexdigest()


def evaluate(groups, rows, predictions):
    result = {}
    for control in ("staticOnly", TAIL):
        pair = paired(groups, rows, predictions[control], predictions[WHOLE])
        result[control] = pair["staticOnly"]
        result[WHOLE] = pair["withTraces"]
        result["gainOver" + control[0].upper() + control[1:]] = dict(
            improvement=pair["improvement"], interval95=pair["interval95"]
        )
    if DESTINATIONS in predictions:
        result[DESTINATIONS] = paired(groups, rows, predictions[TAIL], predictions[DESTINATIONS])[
            "withTraces"
        ]
    return result


def refit(commands, inputs, errors):
    results = {mode: fit(commands, data, errors) for mode, data in inputs.items()}
    for mode, pair in results.items():
        for control, result in zip(results[TAIL], pair):
            for key in ("weights", "probabilities"):
                errors.append(compare(control["staticOnly"][key], result["staticOnly"][key]))
    return results


def predictions(results, language):
    return dict(
        {mode: both[language]["withTraces"]["probabilities"] for mode, both in results.items()},
        staticOnly=results[TAIL][language]["staticOnly"]["probabilities"],
    )


def rolling(commands, inputs, groups, errors):
    indices = [i for i, group in enumerate(groups) if group["count"]]
    bounds = [indices[len(indices) * q // 5] for q in (2, 3, 4)] + [len(groups)]
    offsets = [sum(g["count"] for g in groups[:b]) for b in bounds]
    rows = {k: inputs[k]["train"] + inputs[k]["test"] for k in (TAIL, WHOLE)}
    combined = dict(staticOnly=[], tail256=[], wholeRun=[])
    for i, j in zip(offsets, offsets[1:]):
        folds = {k: dict(inputs[k], train=r[:i], test=r[i:j]) for k, r in rows.items()}
        for key, values in predictions(refit(commands, folds, errors), 0).items():
            combined[key].extend(values)
    return dict(firstRows=offsets[:-1], **evaluate(groups[bounds[0] :], rows[TAIL][offsets[0] :], combined))


def benchmark(directory, commands):
    info, inputs, audit, digest = matrices(directory)
    groups, cut = info["groups"], info["firstTestGroup"]
    reverse = [g["reverse"] for g in groups]
    rows = inputs[TAIL]["test"]
    errors = []
    results = refit(commands, inputs, errors)
    # Verify that the old sensor still gives the published holdout fit.
    for key in ("staticOnly", "withTraces"):
        previous = json.loads((directory / (key + ".json")).read_text())
        errors.append(compare(previous["weights"], results[TAIL][0][key]["weights"]))
    report = dict(
        objective=OBJECTIVE,
        datasetSha256=info["datasetSha256"],
        coverageSha256=digest,
        train=len(inputs[TAIL]["train"]),
        test=len(rows),
        failures=sum(r["y"] for r in rows),
        redCommits=sum(g["failed"] > 0 for g in reverse[cut:]),
    )
    for i, language in enumerate(LANGUAGES):
        report[language] = evaluate(reverse[cut:], rows, predictions(results, i))
    # Both implementations reload the other implementation's weights, including
    # the forward negatives. No forward labels enter any fit.
    forward, model = {}, None
    for arm in ("staticOnly", TAIL, WHOLE):
        mode, key = (TAIL, arm) if arm == "staticOnly" else (arm, "withTraces")
        vectors = [r["x"] for r in inputs[mode]["test"] + audit[mode]]
        for i, command in enumerate(commands):
            other = results[mode][1 - i][key]
            payload = dict(
                schema="smithers.blood.model.v1",
                objective=OBJECTIVE,
                featureSet=mode,
                weights=other["weights"],
                rows=vectors,
            )
            values = run(command, "infer", payload)["probabilities"]
            errors.append(compare(values[: len(rows)], other["probabilities"]))
            if i:
                errors.append(compare(forward[arm], values[len(rows) :]))
            forward[arm] = values[len(rows) :]
            if arm == WHOLE:
                model = dict(payload, rows=vectors[:1])
    report["forward"] = evaluate([g["forward"] for g in groups[cut:]], audit[TAIL], forward)
    report["unseenTargets"] = unseen_targets(groups, cut, rows, results[WHOLE][0])
    report["rolling"] = rolling(commands, inputs, reverse, errors)
    report["maxAbsoluteDifference"] = max(errors)
    return report, model, inputs[WHOLE]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "javascript", "native"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result, model, data = benchmark(
        args.directory, [["node", args.javascript.resolve()], [args.native.resolve()]]
    )
    args.output.mkdir(exist_ok=True, parents=True)
    for key, value in (("comparison", result), ("wholeRun", model)):
        (args.output / (key + ".json")).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    (args.output / "wholeRunDataset.json").write_text(json.dumps(data, allow_nan=False) + "\n")
    print(json.dumps(result, indent=2))
