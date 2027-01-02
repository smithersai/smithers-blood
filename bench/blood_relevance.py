"""Features for a single proposed implementation edit and a prior passing VM trace."""

from collections import Counter
import difflib
import re

from blood_history import TEST, test_body
from blood_matrix import WHOLE, edits, static_features, vector

RANKING = "editRelevance.v1"
COLUMNS = [
    "reachable",
    "inverseDistance",
    "mentionsEditedFunction",
    "editedFunctionRecall",
    "editTokenJaccard",
    "changedWordRecall",
    "nameOverlap",
    "literalOverlap",
    "changedWordPrecision",
    "editedFunctionHit",
    "editedEventShare",
    "editedBranchShare",
    "executedEditRecall",
    "editedCallShare",
    "editedFunctionPrecision",
    "editedEdgeCoverage",
    "maxEditedEdgeCoverage",
    "maxEditedCallShare",
]

# Preserve words inside strings and escaped controls. Ignore line comments and
# common syntax. Multiset differences remove surrounding unchanged identifiers.
LEX = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\n]*|[a-zA-Z0-9_]+')
WORD = re.compile(r"\\[rnt]|[a-zA-Z]+|[0-9]+")
COMMON = set(
    "fn pub priv return true false let if else while move mut test assert match self for in as str".split()
)


def terms(text):
    words, literals = Counter(), Counter()
    for token in LEX.findall(text):
        if token.startswith("//"):
            continue
        for word in WORD.findall(token.lower()):
            if word not in COMMON and (len(word) > 1 or word.isdigit()):
                words[word] += 1
                if token.startswith('"') or word.isdigit():
                    literals[word] += 1
    return words, literals


def changed_terms(before, after, changed):
    words, literals = set(), set()
    for path in changed:
        left, right = (src.get(path, "").splitlines() for src in (before, after))
        for tag, a, b, c, d in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            old = terms("\n".join(left[a:b]))
            new = terms("\n".join(right[c:d]))
            for target, x, y in zip((words, literals), old, new):
                target.update(x - y)
                target.update(y - x)
    return words, literals


def ratio(a, b):
    return a / max(1, b)


# Ignore delimiters inside test names, line comments, strings and characters.
DELIMITERS = re.compile(
    r'\br(#+)"[\s\S]*?"\1|"""[\s\S]*?"""|' r"""//[^\n]*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)'|[{}]"""
)


def block(text):
    match = TEST.match(text)
    if not match:
        raise ValueError("missing test body")
    depth = 0
    for token in DELIMITERS.finditer(text, match.end()):
        if token[0] == "{":
            if not depth:
                start = token.start()
            depth += 1
        elif token[0] == "}" and depth:
            depth -= 1
            if not depth:
                return text[:start], text[start + 1 : token.start()]
    raise ValueError("incomplete test block")


def overlap(body, distance, delta, concepts, scoped=True):
    if scoped:
        name, code = block(body)
    else:
        # Reproduce the declaration windows frozen before the holdout.
        name, _, code = body.partition("{")
    base = static_features("{" + code, distance, delta)
    words, literals = concepts
    content, inputs = terms(code)
    title = terms(name)[0]
    return [
        *base[:2],
        *base[5:8],
        ratio(len(words & content.keys()), len(words)),
        ratio(len(words & title.keys()), len(title)),
        ratio(len(literals & inputs.keys()), len(literals)),
        ratio(len(words & content.keys()), len(content)),
    ]


def static_rows(before, after, changed, candidates):
    delta = edits(before, after, changed)
    concepts = changed_terms(before, after, changed)
    for candidate in candidates:
        key = candidate["target"].partition("#")
        body = test_body((key[0], key[2]), before)
        values = overlap(body, candidate["graphDistance"], delta, concepts)
        yield [round(x, 9) for x in values] + [0] * 9


def features(package, body, distance, delta, concepts, trace, scoped):
    base = vector(package, body, distance, delta, trace, WHOLE)
    static = overlap(body, distance, delta, concepts, scoped)
    edited = delta[0]
    # Count only executed package code here. The old all-event shares remain
    # available separately. A hot library helper must not dominate every signal.
    seen, hit, calls = set(), set(), Counter()
    total, covered, best = 0, 0, 0.0
    prefix = package + ":"
    for f in trace["coverage"]:
        if not f["events"] or not f["symbol"].startswith(prefix):
            continue
        local = f["symbol"][len(prefix) :].split("#")[0].removeprefix(package + ".")
        seen.add(local)
        calls[local] += f["calls"]
        if local in edited:
            hit.add(local)
            n = len(f["edges"])
            taken = sum(e["hits"] > 0 for e in f["edges"])
            total += n
            covered += taken
            best = max(best, ratio(taken, n))
    local_calls = sum(calls.values())
    dynamic = [
        *base[15:18],
        ratio(len(hit), len(edited)),
        ratio(sum(calls[k] for k in hit), local_calls),
        ratio(len(hit), len(seen)),
        ratio(covered, total),
        best,
        ratio(max((calls[k] for k in hit), default=0), local_calls),
    ]
    return [round(x, 9) for x in static + dynamic]


def relevance(package, before, after, changed, observations, scoped=True):
    delta = edits(before, after, changed)
    concepts = changed_terms(before, after, changed)
    for row in observations:
        key = (row["file"], row["name"])
        if row["trace"]["target"] != "#".join(key):
            raise ValueError("trace identity mismatch")
        yield features(
            package, test_body(key, before), row["distance"], delta, concepts, row["trace"], scoped
        )
