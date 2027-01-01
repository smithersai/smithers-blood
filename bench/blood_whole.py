"""Pair whole-run features with the frozen history. A missing or changed example is fatal."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from blood_coverage import path_for, tasks
from blood_history import source
from blood_matrix import COLUMNS, DESTINATIONS, WHOLE, matrix
from blood_prepare import partition


EXTRA = ["missingEvents", *COLUMNS[11:13], "directedEdges", *COLUMNS[14:], "branchDestinations"]


def frozen(directory):
    info = json.loads((directory / "manifest.json").read_text())
    raw = (directory / "dataset.json").read_bytes()
    data = json.loads(raw)
    cut = info["firstTestGroup"]
    groups = info["groups"]
    if (
        hashlib.sha256(raw).hexdigest() != info["datasetSha256"]
        or info["columns"] != COLUMNS
        or cut != partition(groups)
        or len({g["rev"] for g in groups}) != len(groups)
        or sum(g["reverse"]["count"] for g in groups[:cut]) != len(data["train"])
    ):
        raise ValueError("unrecognized design or split")
    return info, data


def measure(t):
    funcs, history = t["coverage"], t["history"]
    edges = [e for f in funcs for e in f["edges"]]
    return Counter(
        observations=1,
        events=t["events"],
        retained=len(history),
        functions=len(funcs),
        executedFunctions=sum(f["events"] > 0 for f in funcs),
        edges=len(edges),
        executedEdges=sum(e["hits"] > 0 for e in edges),
        calls=sum(f["calls"] for f in funcs),
        retainedCalls=sum(e["kind"] == "Call" for e in history),
        transitions=sum(e["hits"] for e in edges),
        retainedTransitions=sum(e["kind"] == "Branch" for e in history),
    )


def pair(repo, directory, receipts, original=None):
    info, data = frozen(directory)
    frozen_rows = {"reverse": data["train"] + data["test"], "forward": info["forwardTest"]}
    features = {key: [] for key in frozen_rows}
    stats = {key: Counter() for key in frozen_rows}
    compilers = set()
    for group, direction in tasks(info):
        with gzip.open(path_for(receipts, group, direction), "rt") as file:
            record = json.load(file)
        rows, expected = record["rows"], group[direction]
        targets = [hashlib.sha256(r["trace"]["target"].encode()).hexdigest() for r in rows]
        if (
            record["rev"] != group["rev"]
            or record["direction"] != direction
            or targets != expected["targets"]
            or len(rows) != expected["count"]
            or sum(r["trace"]["events"] for r in rows) != expected["totalEvents"]
        ):
            raise ValueError("unpaired VM receipts")
        if original:
            folder = "run" if direction == "reverse" else "forward"
            old = json.loads((original / folder / (group["rev"] + ".json")).read_text())["rows"]
            if len(old) != len(rows) or any(
                a["trace"][k] != b["trace"][k]
                for a, b in zip(old, rows)
                for k in ("history", "target", "steps", "events", "passed", "truncated")
            ):
                raise ValueError("VM history changed")
        compilers.add(record["compiler"])
        pkg = group["package"]
        fixed, old = [source(repo, group[r], pkg) for r in ("rev", "parent")]
        baseline, proposal = (fixed, old) if direction == "reverse" else (old, fixed)
        args = pkg, baseline, proposal, group["changed"], rows
        for row, tail, whole, dest in zip(
            rows, matrix(*args), matrix(*args, WHOLE), matrix(*args, DESTINATIONS)
        ):
            index = len(features[direction])
            if tail != frozen_rows[direction][index]["x"] or tail[:10] != whole[:10]:
                raise ValueError(f"changed baseline predictors at {direction} {index}")
            trace = row["trace"]
            if not trace["truncated"] and tail != dest:
                raise ValueError("untruncated feature mismatch")
            stats[direction].update(measure(trace))
            stats[direction].update(tailEditedHit=tail[15], wholeEditedHit=whole[15])
            features[direction].append(whole[10:] + [dest[13]])
    if len(compilers) != 1 or any(len(features[k]) != len(frozen_rows[k]) for k in features):
        raise ValueError("mixed compilers or incomplete cohort")
    return dict(
        datasetSha256=info["datasetSha256"],
        compilerHash=compilers.pop(),
        columns=EXTRA,
        manifestSha256=hashlib.sha256((directory / "manifest.json").read_bytes()).hexdigest(),
        totals=stats,
        **features,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("repo", "directory", "receipts", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument(
        "--original", type=Path, help="optional run/ and forward/ folders to compare every event"
    )
    args = parser.parse_args()
    document = pair(args.repo, args.directory, args.receipts, args.original)
    args.output.write_text(json.dumps(document, separators=(",", ":")).replace("],[", "],\n[") + "\n")
    print(json.dumps(document["totals"], indent=2))
