"""Freeze the shared, chronological design matrix from local VM receipts."""

import argparse
import hashlib
import json
from pathlib import Path

from blood_history import FIRST, TIP, candidates, source
from blood_matrix import COLUMNS, matrix

OBJECTIVE = "blood.vm.assertion-on-fix-reversal.v1"


def receipt(root, change, forward):
    record = json.loads((root / (change["rev"] + ".json")).read_text())
    if any(record[k] != v for k, v in change.items()) or record.get("forward", False) != forward:
        raise ValueError("receipt provenance mismatch")
    rows = record["rows"]
    identities = [r["file"] + "#" + r["name"] for r in rows]
    if len(set(identities)) != len(rows):
        raise ValueError("duplicate test in a revision")
    summary = dict(
        selected=record.get("selected"),
        traced=record.get("traced"),
        count=len(rows),
        failed=sum(r["y"] for r in rows),
        truncated=sum(r["trace"]["truncated"] for r in rows),
        retainedEvents=sum(len(r["trace"]["history"]) for r in rows),
        totalEvents=sum(r["trace"]["events"] for r in rows),
        targets=[hashlib.sha256(k.encode()).hexdigest() for k in identities],
    )
    if "excluded" in record:
        summary["excluded"] = record["excluded"]
    return rows, summary, record.get("compiler")


def examples(change, baseline, proposal, rows):
    vectors = matrix(change["package"], baseline, proposal, change["changed"], rows)
    return [dict(x=x, y=r["y"]) for x, r in zip(vectors, rows)]


def partition(groups):
    """Use first-parent order. Never split one commit across the time boundary."""
    eligible = [i for i, g in enumerate(groups) if g["reverse"]["count"]]
    if len(eligible) < 4:
        raise ValueError("too few paired commits")
    return eligible[len(eligible) * 7 // 10]


def prepare(repo, reverse, forward):
    groups, examples_by_commit, compilers = [], [], set()
    for change in candidates(repo):
        prior, a, ca = receipt(reverse, change, False)
        ordinary, b, cb = receipt(forward, change, True)
        compilers.update(h for h in (ca, cb) if h)
        groups.append(dict(**change, reverse=a, forward=b))
        if not prior and not ordinary:
            examples_by_commit.append(([], []))
            continue
        fixed, old = [source(repo, change[r], change["package"]) for r in ("rev", "parent")]
        # A VM workspace head can survive file edits. Use the pinned Git trees for change identity.
        if not any(fixed.get(f) != old.get(f) for f in change["changed"]):
            raise ValueError("expected an implementation change")
        examples_by_commit.append(
            (examples(change, fixed, old, prior), examples(change, old, fixed, ordinary))
        )
    if len(compilers) != 1:
        raise ValueError("mismatched compiler hashes")
    cut = partition(groups)
    train, test, audit = [], [], []
    for i, (reverse_rows, forward_rows) in enumerate(examples_by_commit):
        if i < cut:
            train.extend(reverse_rows)
        else:
            test.extend(reverse_rows)
            audit.extend(forward_rows)
    dataset = dict(schema="smithers.blood.dataset.v1", objective=OBJECTIVE, train=train, test=test)
    manifest = dict(
        repository="https://github.com/anomalyco/blood",
        first=FIRST,
        tip=TIP,
        compiler="0.0.30",
        compilerHash=compilers.pop(),
        columns=COLUMNS,
        firstTestGroup=cut,
        groups=groups,
        forwardTest=audit,
    )
    return dataset, manifest


def write_inputs(directory, dataset, manifest):
    directory.mkdir(exist_ok=True, parents=True)

    def array(rows):
        return "[\n" + ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n]"

    text = '{\n"schema":"smithers.blood.dataset.v1",\n"objective":' + json.dumps(dataset["objective"])
    text += ',\n"train":' + array(dataset["train"]) + ',\n"test":' + array(dataset["test"]) + "\n}\n"
    (directory / "dataset.json").write_text(text)
    manifest["datasetSha256"] = hashlib.sha256(text.encode()).hexdigest()
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "reverse", "forward", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write_inputs(args.output, *prepare(args.repo, args.reverse, args.forward))
