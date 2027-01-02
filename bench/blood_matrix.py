"""Construct paired static and trace observations without consulting outcomes."""

import difflib
import math
from collections import Counter
from blood_history import FUNC, TOKEN, is_test, test_body

COLUMNS = [
    "reachable",
    "inverseDistance",
    "testTokens",
    "assertions",
    "decisions",
    "mentionsEditedFunction",
    "editedFunctionRecall",
    "editTokenJaccard",
    "churn",
    "vmSteps",
    "truncated",
    "localFunctions",
    "calls",
    "branchSites",
    "branchShare",
    "editedFunctionHit",
    "editedEventShare",
    "editedBranchShare",
]


def scale(value, cap):
    return min(1.0, math.log1p(value) / math.log1p(cap))


def functions(text):
    matches = list(FUNC.finditer(text))
    return {
        m[1]: text[m.start() : matches[i + 1].start() if i + 1 < len(matches) else len(text)].strip()
        for i, m in enumerate(matches)
    }


def edits(before, after, changed):
    """Diff only implementation files. Never include a commit message or a test diff."""
    names, tokens, churn = set(), set(), 0
    counts = Counter(name for path, text in before.items() for name in functions(text))
    for path in changed:
        a, b = before.get(path, ""), after.get(path, "")
        left, right = functions(a), functions(b)
        names.update(name for name in left if left[name] != right.get(name) and counts[name] == 1)
        lines, other = a.splitlines(), b.splitlines()
        matcher = difflib.SequenceMatcher(None, lines, other, autojunk=False)
        for kind, i, j, k, end in matcher.get_opcodes():
            if kind != "equal":
                churn += j - i + end - k
                tokens.update(TOKEN.findall(" ".join(lines[i:j] + other[k:end])))
    return names, tokens, churn


TAIL = "tail256"
WHOLE = "wholeRun"
DESTINATIONS = "wholeRunDestinations"


def counts(trace, mode):
    """Project either sensor to (symbol, events, calls, branch hits by site)."""
    if mode == TAIL:
        for event in trace["history"]:
            edges = [(event["block"], 1)] if event["kind"] == "Branch" else []
            yield event["symbol"], 1, int(event["kind"] == "Call"), edges
        return
    if mode not in (WHOLE, DESTINATIONS):
        raise ValueError("unknown feature set")
    coverage = trace.get("coverage")
    if not coverage or trace["events"] <= 0 or sum(f["events"] for f in coverage) != trace["events"]:
        raise ValueError("requires complete VM coverage")
    for f in coverage:
        if not f["events"]:
            continue
        edges = []
        for edge in f["edges"]:
            if edge["hits"]:
                site = (f["id"], edge["source"], edge["target"]) if mode == WHOLE else edge["target"]
                edges.append((site, edge["hits"]))
        yield f["symbol"], f["events"], f["calls"], edges


def static_features(body, distance, delta):
    names, tokens, churn = delta
    words = TOKEN.findall(body.partition("{")[2])
    identifiers = set(words)
    mentions = sum(name.split(".")[-1] in identifiers for name in names)
    return [
        int(distance >= 0),
        1 / (1 + distance) if distance >= 0 else 0,
        scale(len(words), 1024),
        scale(words.count("assert"), 32),
        scale(sum(w in ("if", "match", "while", "for", "loop", "catch") for w in words), 32),
        int(mentions > 0),
        mentions / max(1, len(names)),
        len(tokens & identifiers) / max(1, len(tokens | identifiers)),
        scale(churn, 2048),
    ]


def vector(package, body, distance, delta, trace, mode=TAIL):
    """Use a prior passing observation and a proposed implementation diff only."""
    if not body or not trace["passed"] or trace["stop"] != "Complete" or trace["engine"] != "vm":
        raise ValueError("missing body or passing VM observation")
    names = delta[0]
    static = static_features(body, distance, delta)
    prefix = package + ":"
    functions_seen, branches = set(), set()
    calls = decisions = hits = affected_branches = total = 0
    for name, events, entries, edges in counts(trace, mode):
        symbol = name.split("#")[0]
        local = symbol.removeprefix(prefix).removeprefix(package + ".") if symbol.startswith(prefix) else None
        if local:
            functions_seen.add(local)
        total += events
        calls += entries
        if local in names:
            hits += events
        for site, count in edges:
            branches.add((symbol, site))
            decisions += count
            if local in names:
                affected_branches += count
    n = max(1, total)
    dynamic = [
        scale(trace["steps"], 10_000_000),
        int(mode == TAIL and trace["truncated"]),
        scale(len(functions_seen), 64),
        scale(calls, 128),
        scale(len(branches), 128),
        decisions / n,
        int(hits > 0),
        hits / n,
        affected_branches / max(1, decisions),
    ]
    return [round(v, 9) for v in static + dynamic]


def matrix(package, before, after, changed, observations, mode=TAIL):
    delta = edits(before, after, changed)
    for row in observations:
        key = (row["file"], row["name"])
        if row["trace"]["target"] != "#".join(key):
            raise ValueError("trace identity mismatch")
        yield vector(package, test_body(key, before), row["distance"], delta, row["trace"], mode)


def inference(model, before, after, evidence):
    """Adapt a trusted prior plugin report for either CLI, in evidence.traces order."""
    import re

    if model["schema"] != "smithers.blood.model.v1" or evidence["schema"] != "smithers.blood.v1":
        raise ValueError("expected a Blood model and prior evidence")
    package = re.search(r'\bname:\s*"(\w+)"', before["package.blood"])
    if not package or before["package.blood"] != after.get("package.blood"):
        raise ValueError("requires one package with an unchanged manifest")
    changed = [
        p for p in sorted(before.keys() | after.keys()) if not is_test(p) and before.get(p) != after.get(p)
    ]
    if not changed or sorted(evidence["change"]["files"]) != changed:
        raise ValueError("collect prior evidence for exactly the changed implementation files")
    from blood_relevance import RANKING, relevance, static_rows

    if model.get("featureSet") == RANKING and len(model["weights"]) == 10:
        rows = list(static_rows(before, after, changed, evidence["change"]["candidates"]))
        if not rows:
            raise ValueError("expected at least one test candidate")
        return dict(model, rows=rows)
    distances = {c["target"]: c["graphDistance"] for c in evidence["change"]["candidates"]}
    rows = []
    for t in evidence["traces"]:
        path, _, name = t["target"].partition("#")
        rows.append(dict(file=path, name=name, trace=t, distance=distances[t["target"]]))
    if not rows:
        raise ValueError("collect at least one passing VM trace")
    if model.get("featureSet") == RANKING:
        return dict(model, rows=list(relevance(package[1], before, after, changed, rows)))
    return dict(
        model, rows=list(matrix(package[1], before, after, changed, rows, model.get("featureSet", TAIL)))
    )


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    def sources(root):
        return {
            p.relative_to(root).as_posix(): p.read_text()
            for p in root.rglob("*.blood")
            if p.is_file() and not p.is_symlink() and ".blood" not in p.relative_to(root).parts
        }

    parser = argparse.ArgumentParser(
        description="Prepare inference rows from trusted standalone package snapshots"
    )
    for key in ("model", "before", "after", "report"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            inference(
                json.loads(args.model.read_text()),
                sources(args.before),
                sources(args.after),
                json.loads(args.report.read_text())["evidence"],
            )
        )
    )
