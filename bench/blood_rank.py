"""Compare within-commit ranking against pointwise classification on future fixes."""

import argparse
import hashlib
import json
from math import comb
from pathlib import Path
from statistics import mean

from blood_benchmark import TOLERANCE, VARIANTS, aggregate, compare, fit, paired, per_commit, run
from blood_comparison import LANGUAGES, matrices
from blood_history import PACKAGES, TIP
from blood_matrix import COLUMNS as ORIGINAL, WHOLE
from blood_prepare import OBJECTIVE
from blood_rank_prepare import END
from blood_relevance import COLUMNS, RANKING


def first(labels, scores):
    """Expected first hit and reciprocal rank with uniform permutations of ties."""
    order = sorted(range(len(labels)), key=scores.__getitem__, reverse=True)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and scores[order[i]] - scores[order[j]] <= TOLERANCE:
            j += 1
        n, k = j - i, sum(labels[t] for t in order[i:j])
        if k:
            # Fix the first failure at place r in the tie and choose k-1 later slots.
            mrr = sum(comb(n - r, k - 1) / comb(n, k) / (i + r) for r in range(1, n - k + 2))
            return dict(hit=k / n if not i else 0, reciprocal=mrr, earliest=i + 1, latest=j - k + 1)
        i = j
    return None


def summarize(groups, rows, scores):
    metrics = aggregate(per_commit(groups, rows, scores))
    ranks, i = {}, 0
    for g in groups:
        j = i + g["count"]
        if g["failed"]:
            ranks[g["rev"]] = first([r["y"] for r in rows[i:j]], scores[i:j])
        i = j
    return dict(**metrics, mrr=mean(v["reciprocal"] for v in ranks.values()) if ranks else None), ranks


def dataset(train, test, groups=None):
    data = dict(schema="smithers.blood.dataset.v1", objective=OBJECTIVE, train=train, test=test)
    if groups is not None:
        data["rankGroups"] = [g["count"] for g in groups if g["count"]]
    return data


def core(rows):
    # Control for the six retained overlap and trace features without any new inputs.
    return [
        dict(x=[v if i in (5, 6, 7, 15, 16, 17) else 0 for i, v in enumerate(r["x"])], y=r["y"]) for r in rows
    ]


def design(directory):
    info, inputs, _, digest = matrices(directory)
    raw = (directory / "ranking.json").read_bytes()
    d = json.loads(raw)
    old = inputs[WHOLE]
    train = old["train"] + old["test"]
    prior = [dict(g["reverse"], rev=g["rev"]) for g in info["groups"]]
    later = d["groups"]
    revs = {g["rev"] for g in prior + later}
    if (
        len(revs) != len(prior) + len(later)
        or d["after"] != TIP
        or d["through"] != END
        or d["columns"] != COLUMNS
        or d["featureSet"] != RANKING
        or d["coverageSha256"] != digest
        or len(d["development"]) != len(train)
        or len(later) != 13
        or d["candidates"] != 39
        or any(
            g["count"] != len(set(g["targets"])) or not g["count"] <= g["traced"] <= g["selected"]
            for g in later
        )
    ):
        raise ValueError("unrecognized ranking design")
    updated = [dict(x=x, y=r["y"]) for x, r in zip(d["development"], train)]
    test = [dict(x=r["whole"], y=r["y"]) for r in d["test"]]
    fresh = [dict(x=r["x"], y=r["y"]) for r in d["test"]]
    cut, n = info["firstTestGroup"], len(old["train"])
    if len(d["scopedStatic"]) != len(train) + len(test) or any(len(x) != 9 for x in d["scopedStatic"]):
        raise ValueError("incomplete scoped static features")
    scoped = [dict(x=x + r["x"][9:], y=r["y"]) for x, r in zip(d["scopedStatic"], updated + fresh)]
    designs = dict(
        scoped=dataset(scoped[: len(train)], scoped[len(train) :], prior),
        oldDevelopment=old,
        newDevelopment=dataset(updated[:n], updated[n:], prior[:cut]),
        baseline=dataset(train, test),
        retained=dataset(core(train), core(test), prior),
        pointwise=dataset(updated, fresh),
        ranked=dataset(updated, fresh, prior),
    )
    known = {(g["package"], t) for g in info["groups"] for t in g["reverse"]["targets"]}
    return designs, prior[cut:], later, known, hashlib.sha256(raw).hexdigest()


def slices(groups, ranks):
    def hit(subset):
        red = [g for g in subset if g["failed"]]
        return dict(
            red=len(red),
            firstHit={
                arm: mean(rr[g["rev"]]["hit"] for g in red) if red else None for arm, rr in ranks.items()
            },
        )

    return dict(
        mixed=hit([g for g in groups if g["failed"] < g["count"]]),
        originalPackages=hit([g for g in groups if g["package"] in PACKAGES]),
        additionalPackages=hit([g for g in groups if g["package"] not in PACKAGES]),
    )


def unseen(groups, rows, known, predictions):
    subset, indices, i = [], [], 0
    for g in groups:
        keep = [i + j for j, t in enumerate(g["targets"]) if (g["package"], t) not in known]
        indices.extend(keep)
        subset.append(dict(rev=g["rev"], count=len(keep), failed=sum(rows[j]["y"] for j in keep)))
        i += g["count"]
    return dict(
        rows=len(indices),
        failures=sum(g["failed"] for g in subset),
        red=sum(g["failed"] > 0 for g in subset),
        results={
            k: summarize(subset, [rows[j] for j in indices], [p[j] for j in indices])[0]
            for k, p in predictions.items()
        },
    )


def misses(groups, designs, fits):
    """Account for the original winner's margin in log odds, using the first fitted CLI."""
    examples = designs["oldDevelopment"]["test"]
    report, start = {}, 0
    for group in groups:
        subset = range(start, start + group["count"])
        start += group["count"]
        if not group["failed"]:
            continue
        scores = fits["oldDevelopment"][0]["withTraces"]["probabilities"]
        winner = max(subset, key=scores.__getitem__)
        if examples[winner]["y"]:
            continue
        failure = max((j for j in subset if examples[j]["y"]), key=scores.__getitem__)
        case = dict(
            passingTarget=group["targets"][winner - subset.start],
            failingTarget=group["targets"][failure - subset.start],
        )
        for name, columns in (("oldDevelopment", ORIGINAL), ("newDevelopment", COLUMNS)):
            arm = fits[name][0]["withTraces"]
            rows = designs[name]["test"]
            terms = {
                key: w * (b - a)
                for key, w, a, b in zip(columns, arm["weights"][1:], rows[winner]["x"], rows[failure]["x"])
                if a != b
            }
            case[name] = dict(
                passing=arm["probabilities"][winner],
                failing=arm["probabilities"][failure],
                failureMinusPassLogit=terms,
            )
        report[group["rev"]] = case
    return report


def benchmark(directory, commands):
    designs, dev, groups, known, digest = design(directory)
    errors = []
    fits = {name: fit(commands, data, errors) for name, data in designs.items()}
    old = json.loads((directory / "wholeRun.json").read_text())
    errors.append(compare(old["weights"], fits["oldDevelopment"][0]["withTraces"]["weights"]))
    data = designs["scoped"]
    models = {}
    report = dict(
        objective=OBJECTIVE,
        rankingSha256=digest,
        misses=misses(dev, designs, fits),
        train=len(data["train"]),
        trainingCommits=len(data["rankGroups"]),
        test=len(data["test"]),
    )
    for i, language in enumerate(LANGUAGES):
        predictions, metrics, ranks = {}, {}, {}
        for name, result in fits.items():
            development = name.endswith("Development")
            for key in VARIANTS:
                label = name + ("Static" if key == "staticOnly" else "Full")
                scores = result[i][key]["probabilities"]
                metrics[label], ranks[label] = summarize(
                    dev if development else groups, designs[name]["test"], scores
                )
                if not development:
                    predictions[label] = scores
        report[language] = metrics
        if i == 0:
            report["developmentRanks"] = {k: v for k, v in ranks.items() if k.endswith("DevelopmentFull")}
            report["freshRanks"] = {
                k: ranks[k]
                for k in (
                    "baselineStatic",
                    "baselineFull",
                    "rankedStatic",
                    "rankedFull",
                    "scopedStatic",
                    "scopedFull",
                )
            }
            report["slices"] = slices(groups, report["freshRanks"])
            report["unseenTargets"] = unseen(groups, data["test"], known, predictions)
            report["comparisons"] = {}
            for left, right in [
                ("baselineFull", "rankedFull"),
                ("rankedStatic", "rankedFull"),
                ("baselineStatic", "rankedStatic"),
            ]:
                result = paired(groups, data["test"], predictions[left], predictions[right])
                report["comparisons"][left + "Vs" + right[0].upper() + right[1:]] = dict(
                    baseline=left,
                    candidate=right,
                    improvement=result["improvement"],
                    interval95=result["interval95"],
                )
        for key in VARIANTS:
            other = fits["scoped"][1 - i][key]
            payload = dict(
                schema="smithers.blood.model.v1",
                objective=OBJECTIVE,
                featureSet=RANKING,
                weights=other["weights"],
                rows=[r["x"] for r in data["test"]],
            )
            values = run(commands[i], "infer", payload)["probabilities"]
            errors.append(compare(values, other["probabilities"]))
            if i:
                name = "rankedStatic" if key == "staticOnly" else "ranked"
                models[name] = dict(payload, rows=payload["rows"][:1])
    report["maxAbsoluteDifference"] = max(errors)
    return report, models, data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "javascript", "native"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report, models, data = benchmark(
        args.directory, [["node", args.javascript.resolve()], [args.native.resolve()]]
    )
    args.output.mkdir(exist_ok=True, parents=True)
    for name, value in dict(**models, rankingReport=report, rankingDataset=data).items():
        (args.output / (name + ".json")).write_text(
            json.dumps(value, indent=2 if value is not data else None, allow_nan=False) + "\n"
        )
    print(json.dumps(report["blood"], indent=2))
