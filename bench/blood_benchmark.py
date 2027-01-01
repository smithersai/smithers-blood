"""Train through both production CLIs and compare paired, out-of-time predictions."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import subprocess

from blood_matrix import COLUMNS
from blood_prepare import OBJECTIVE, partition

VARIANTS = ("staticOnly", "withTraces")
METRICS = ("brier", "logLoss", "firstHit")
TOLERANCE = 1e-12


def run(command, op, payload):
    result = subprocess.run(
        [*command, "predict", "blood", op],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        timeout=180,
        check=True,
    )
    value = json.loads(result.stdout)
    if value["objective"] != OBJECTIVE:
        raise ValueError("wrong training objective")
    return value


def compare(a, b):
    if len(a) != len(b):
        raise ValueError("inconsistent vector length")
    differences = [abs(x - y) for x, y in zip(a, b)]
    if not all(d <= TOLERANCE for d in differences):
        raise ValueError("inconsistent or nonfinite results")
    return max(differences, default=0.0)


def losses(y, p):
    if not 0 <= p <= 1:
        raise ValueError("invalid probability")
    q = min(1 - 1e-12, max(1e-12, p))
    return (y - p) ** 2, -math.log(q if y else 1 - q)


def per_commit(groups, examples, probabilities):
    """Report expected top-one accuracy on red commits with uniform tie breaking."""
    output, start = [], 0
    for g in groups:
        stop = start + g["count"]
        labels = [r["y"] for r in examples[start:stop]]
        values = probabilities[start:stop]
        if sum(labels) != g["failed"] or len(values) != len(labels) or len(labels) != g["count"]:
            raise ValueError("inconsistent manifest counts")
        start = stop
        if not values:
            continue
        brier, loss = zip(*(losses(y, p) for y, p in zip(labels, values)))
        best = max(values)
        ties = [y for y, p in zip(labels, values) if best - p <= TOLERANCE]
        output.append(
            (
                len(labels),
                sum(brier),
                sum(loss),
                int(any(labels)),
                statistics.mean(ties) if any(labels) else 0.0,
            )
        )
    if start != len(examples) or start != len(probabilities):
        raise ValueError("unassigned test rows")
    return output


def aggregate(blocks):
    n, squared, log, red, hit = [sum(values) for values in zip(*blocks)]
    return dict(brier=squared / n, logLoss=log / n, firstHit=hit / red if red else None)


def paired(groups, examples, static, traces):
    blocks = [per_commit(groups, examples, p) for p in (static, traces)]
    a, b = map(aggregate, blocks)

    def improvements(left, right):
        return {
            k: (right[k] - left[k] if k == "firstHit" else left[k] - right[k])
            for k in METRICS
            if left[k] is not None
        }

    # Paired cluster resampling, conditional on the trained models.
    samples = {k: [] for k in METRICS}
    rng = random.Random(816)
    for _ in range(2000):
        indices = rng.choices(range(len(blocks[0])), k=len(blocks[0]))
        left, right = [aggregate([arm[i] for i in indices]) for arm in blocks]
        for k, value in improvements(left, right).items():
            samples[k].append(value)
    bounds = {}
    for k, draws in samples.items():
        if draws:
            draws.sort()
            bounds[k] = [draws[int(q * (len(draws) - 1))] for q in (0.025, 0.975)]
    return dict(
        commits=len(blocks[0]),
        redCommits=sum(g["failed"] > 0 for g in groups),
        rows=len(examples),
        failures=sum(r["y"] for r in examples),
        staticOnly=a,
        withTraces=b,
        improvement=improvements(a, b),
        interval95=bounds,
    )


def fit(commands, data, errors):
    reports = [run(cmd, "fit", data) for cmd in commands]
    for model in VARIANTS:
        for prop in ("weights", "probabilities"):
            errors.append(compare(*(result[model][prop] for result in reports)))
        for result in reports:
            arm = result[model]
            error = [losses(row["y"], p) for row, p in zip(data["test"], arm["probabilities"])]
            errors.append(compare([arm["brier"], arm["logLoss"]], list(map(statistics.mean, zip(*error)))))
    return reports


def rolling(commands, data, groups, errors):
    rows = data["train"] + data["test"]
    indices = [i for i, g in enumerate(groups) if g["count"]]
    predictions = [[], []]
    bounds = [indices[len(indices) * q // 5] for q in (2, 3, 4)] + [len(groups)]
    offsets = [sum(g["count"] for g in groups[:i]) for i in bounds]
    for i, j in zip(offsets, offsets[1:]):
        fold = dict(data, train=rows[:i], test=rows[i:j])
        results = fit(commands, fold, errors)
        for p, model in zip(predictions, VARIANTS):
            p.extend(results[0][model]["probabilities"])
    return dict(firstRows=offsets[:-1], **paired(groups[bounds[0] :], rows[offsets[0] :], *predictions))


def unseen_targets(groups, cut, examples, result):
    """Audit the same frozen fits after removing tests observed in training."""
    seen = {(g["package"], key) for g in groups[:cut] for key in g["reverse"]["targets"]}
    selection, reduced = [], []
    i = 0
    for g in groups[cut:]:
        keys = g["reverse"]["targets"]
        keep = [i + j for j, key in enumerate(keys) if (g["package"], key) not in seen]
        reduced.append(dict(count=len(keep), failed=sum(examples[j]["y"] for j in keep)))
        selection.extend(keep)
        i += len(keys)
    if not selection:
        return None
    return paired(
        reduced,
        [examples[j] for j in selection],
        *([result[k]["probabilities"][j] for j in selection] for k in VARIANTS),
    )


def benchmark(directory, commands):
    raw = (directory / "dataset.json").read_bytes()
    data = json.loads(raw)
    info = json.loads((directory / "manifest.json").read_text())
    if hashlib.sha256(raw).hexdigest() != info["datasetSha256"] or info["columns"] != COLUMNS:
        raise ValueError("unexpected features or dataset")
    groups, cut = info["groups"], info["firstTestGroup"]
    if cut != partition(groups) or len(set(g["rev"] for g in groups)) != len(groups):
        raise ValueError("invalid split")
    replay = [g["reverse"] for g in groups]
    if sum(g["count"] for g in replay[:cut]) != len(data["train"]):
        raise ValueError("unexpected training boundary")
    errors = []
    ts, native = fit(commands, data, errors)
    report = dict(
        objective=OBJECTIVE,
        datasetSha256=info["datasetSha256"],
        training=dict(
            commits=sum(g["count"] > 0 for g in replay[:cut]),
            rows=len(data["train"]),
            failures=sum(r["y"] for r in data["train"]),
        ),
    )
    for language, result in (("typescriptVibe", ts), ("blood", native)):
        report[language] = paired(replay[cut:], data["test"], *(result[k]["probabilities"] for k in VARIANTS))
    report["unseenTargets"] = unseen_targets(groups, cut, data["test"], ts)
    # Keep only step count and truncation to separate path information from coarse counters.
    coarse = dict(data)
    for key in ("train", "test"):
        coarse[key] = [dict(r, x=r["x"][:11] + [0] * 7) for r in data[key]]
    counters = fit(commands, coarse, errors)[0]
    errors.append(compare(ts["staticOnly"]["probabilities"], counters["staticOnly"]["probabilities"]))
    report["countersVsFull"] = paired(
        replay[cut:], data["test"], counters["withTraces"]["probabilities"], ts["withTraces"]["probabilities"]
    )
    report["countersVsFull"]["countersOnly"] = report["countersVsFull"].pop("staticOnly")
    report["rolling"] = rolling(commands, data, replay, errors)
    # Each CLI must reproduce the other implementation's predictions from saved weights.
    rows = [r["x"] for r in data["test"] + info["forwardTest"]]
    predictions = []
    artifacts = {}
    for k in VARIANTS:
        for command, provider in zip(commands, (native, ts)):
            payload = dict(
                schema="smithers.blood.model.v1",
                objective=OBJECTIVE,
                weights=provider[k]["weights"],
                rows=rows,
            )
            p = run(command, "infer", payload)["probabilities"]
            errors.append(compare(p[: len(data["test"])], provider[k]["probabilities"]))
            if provider is native:
                first = p
            else:
                errors.append(compare(first, p))
        predictions.append(p[len(data["test"]) :])
        artifacts[k] = dict(payload, rows=rows[:1])
    if info["forwardTest"]:
        report["forward"] = paired([g["forward"] for g in groups[cut:]], info["forwardTest"], *predictions)
    report["maxAbsoluteDifference"] = max(errors)
    report["observations"] = dict(
        reverse=dict(
            rows=sum(g["count"] for g in replay),
            truncated=sum(g["truncated"] for g in replay),
            retainedEvents=sum(g["retainedEvents"] for g in replay),
            totalEvents=sum(g["totalEvents"] for g in replay),
        ),
        forward=dict(
            rows=sum(g["forward"]["count"] for g in groups),
            failures=sum(g["forward"]["failed"] for g in groups),
        ),
    )
    return report, artifacts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("javascript", type=Path, help="packages/ci/bin/smithers-ci.mjs")
    parser.add_argument("native", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result, models = benchmark(args.directory, [["node", args.javascript.resolve()], [args.native.resolve()]])
    args.output.mkdir(exist_ok=True, parents=True)
    for name, document in dict(models, report=result).items():
        (args.output / (name + ".json")).write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result, indent=2))
