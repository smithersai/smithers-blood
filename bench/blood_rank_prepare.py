"""Replay the next first-parent interval and pair it with the frozen training observations."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path

from blood_comparison import matrices
from blood_coverage import path_for
from blood_history import TIP, fixes, git, replay, source, standalone
from blood_matrix import WHOLE, matrix
from blood_relevance import COLUMNS, RANKING, relevance, static_rows

END = "cb8f80e2937f676319ed6b19220b8dc81750f0a4"


def cohort(repo):
    log = git(repo, "log", "--first-parent", "--format=%H%x09%ct%x09%s", TIP + ".." + END).decode()
    commits = log.splitlines()
    if len(commits) != 452 or git(repo, "rev-parse", commits[-1][:40] + "^").decode().strip() != TIP:
        raise ValueError("incomplete fresh first-parent history")
    groups = list(fixes(repo, log))
    eligible = []
    for g in groups:
        path = ":pkg/" + g["package"] + "/package.blood"
        # fixes() already rejects any change to the manifest.
        fixed = {"package.blood": git(repo, "show", g["rev"] + path).decode()}
        if standalone(fixed, fixed):
            eligible.append(g)
    return len(groups), eligible


def collect(repo, fresh, g, cli):
    path = fresh / (g["rev"] + ".json.gz")
    if not path.exists() and cli:
        try:
            receipt = replay(repo, g, cli.resolve(), instrumented=True)
        except ValueError as exc:
            if str(exc) != "no eligible test":
                raise
            receipt = dict(**g, excluded=str(exc), selected=0, traced=0, rows=[])
        with gzip.open(path.with_suffix(".tmp"), "wt", compresslevel=3) as f:
            json.dump(receipt, f, separators=(",", ":"))
        path.with_suffix(".tmp").replace(path)
    with gzip.open(path) as f:
        record = json.load(f)
    if any(record[k] != v for k, v in g.items()):
        raise ValueError("wrong fresh commit")
    return record


def extract(repo, group, receipt, compiler):
    if receipt["rev"] != group["rev"] or receipt["compiler"] != compiler:
        raise ValueError("wrong VM receipt")
    pkg = group["package"]
    fixed, parent = [source(repo, group[k], pkg) for k in ("rev", "parent")]
    observations = receipt["rows"]
    keys = [hashlib.sha256(r["trace"]["target"].encode()).hexdigest() for r in observations]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate target")
    args = pkg, fixed, parent, group["changed"], observations
    window = list(relevance(*args, scoped=False))
    candidates = [dict(target=r["trace"]["target"], graphDistance=r["distance"]) for r in observations]
    scoped = [x[:9] for x in static_rows(fixed, parent, group["changed"], candidates)]
    return keys, list(matrix(*args, WHOLE)), window, scoped


def prepare(repo, directory, old, fresh, cli=None, workers=1):
    info, matrices_by_sensor, _, digest = matrices(directory)
    compiler = json.loads((directory / "coverage.json").read_bytes())["compilerHash"]
    original = matrices_by_sensor[WHOLE]
    rows = original["train"] + original["test"]
    development, scoped = [], []
    for group in info["groups"]:
        expected = group["reverse"]
        if not expected["count"]:
            continue
        with gzip.open(path_for(old, group, "reverse")) as f:
            receipt = json.load(f)
        keys, whole, features, blocks = extract(repo, group, receipt, compiler)
        start = len(development)
        if (
            receipt["direction"] != "reverse"
            or keys != expected["targets"]
            or whole != [r["x"] for r in rows[start : start + expected["count"]]]
        ):
            raise ValueError("development examples changed")
        development.extend(features)
        scoped.extend(blocks)
    if len(development) != len(rows):
        raise ValueError("incomplete training data")

    candidates, eligible = cohort(repo)
    fresh.mkdir(exist_ok=True, parents=True)
    groups, test = [], []
    with ThreadPoolExecutor(workers) as pool:
        for r in pool.map(lambda g: collect(repo, fresh, g, cli), eligible):
            group = {
                k: r[k]
                for k in ("rev", "parent", "timestamp", "package", "tests", "changed", "selected", "traced")
            }
            if r.get("excluded") == "no eligible test" and not r["selected"] and not r["rows"]:
                groups.append(dict(**group, excluded=r["excluded"], count=0, failed=0, targets=[]))
                continue
            targets, whole, features, blocks = extract(repo, group, r, compiler)
            scoped.extend(blocks)
            labels = [row["y"] for row in r["rows"]]
            if not (0 < len(labels) <= r["traced"] <= r["selected"]) or not set(labels) <= {0, 1}:
                raise ValueError("invalid fresh counts")
            groups.append(dict(**group, count=len(labels), failed=sum(labels), targets=targets))
            test.extend(dict(x=x, whole=w, y=y) for x, w, y in zip(features, whole, labels))
    return dict(
        featureSet=RANKING,
        columns=COLUMNS,
        compilerHash=compiler,
        coverageSha256=digest,
        after=TIP,
        through=END,
        candidates=candidates,
        development=development,
        groups=groups,
        test=test,
        scopedStatic=scoped,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "directory", "old", "fresh", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--cli", type=Path, help="collect missing receipts with this native analyzer")
    args = vars(parser.parse_args())
    path = args.pop("output")
    data = prepare(**args)
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
