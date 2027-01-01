"""Offline scoring and Code Mode proof for two saved OpenCode runs.

python3 test/opencode_saved_contract.py /path/to/smithers-ci /path/to/codemode \\
    /path/to/smithers-repo Run-77775.json Run-77922.json

Use Blood 0.0.30, Bun, the matching installed Code Mode provider and a local
Smithers Git object store with both pinned commits. An isolated runner can
take a JSON bundle of excerpts(repo) as its third argument instead. Both
routes check identical module bytes before Bun runs anything.

No checkout, download or OpenCode code execution. The saved graph inputs
are anchored to these recordings. This verifies the scoring and projection
given those inputs. It does not reproduce discovery or attest execution.
Run #77775 has a single recorded batch, with the rest unaudited. Run #77922
has a full native result, with every target retained.
"""

from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CI = HERE.parent / "packages/ci"
BUN = "6f2a69ca1f9d6b22fee783c7ac08813bc5257c51"
BLOOD = "1737ced2cff41827520e37a5a20c4cef7bb518ce"
PATHS = "smithers/build/targets/src/internal/analysis/Paths"
MODEL = "398c38f098e3fd6b9010aaa0a1eb40f4c862526c5660ba98e7ff32a330f6ddd1"
# Line numbers are inclusive. No imports from upstream, workspace discovery,
# model training, checkout reads, process adapters or CLI entrypoints.
EXCERPTS = {
    "bun": (BUN, [
        (PATHS, [(7, 109)]),
        ("Signals", [(19, 157), (174, 322), (361, 397)]),
        ("Features", [(107, 118), (141, 153), (167, 301), (504, 690)]),
        ("Prior", [(30, 35), (58, 164), (264, 282)]),
        ("Gbdt", [(452, 507)]),
        ("Rules", [(266, 278), (337, 346)]),
        ("BunSelection", [(38, 148)]),
        ("FileTestCommand", [(92, 133)]),
    ]),
    # 6f2a69c predates the blood:test rule for unit-level direct matches.
    "blood": (BLOOD, [
        (PATHS, [(7, 73)]),
        ("ci/src/chain/Classifier", [(42, 94)]),
        ("Signals", [(20, 107), (124, 272), (311, 347)]),
        ("Features", [(107, 118), (141, 153), (167, 309), (512, 720)]),
        ("Prior", [(35, 141)]),
        ("ci/src/chain/Math", [(332, 337)]),
    ]),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def excerpts(repo):
    # Only trusted Smithers objects. Read the pinned blobs without checking
    # them out, following replacements, or allowing a missing object fetch.
    result = {}
    for name, (revision, sources) in EXCERPTS.items():
        parts = []
        for module, ranges in sources:
            path = module if "/" in module else "ci/src/predictive/" + module
            src = subprocess.check_output(
                ["git", "--no-replace-objects", "-C", repo, "-c", "protocol.allow=never",
                 "show", "--no-ext-diff", "--no-textconv", f"{revision}:packages/{path}.ts"],
                stdin=subprocess.DEVNULL, timeout=15, env={"PATH": os.defpath,
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"})
            lines = src.decode().splitlines(keepends=True)
            parts.extend("".join(lines[first-1:last]) for first, last in ranges)
            if module == "Features":
                parts.append("}")  # End HistoryIndex after the extract method.
        result[name] = "\n".join(parts)
    return result


def references(source, work):
    # A private offline runner may receive only the two extracted strings.
    parts = json.loads(source.read_bytes()) if source.is_file() else excerpts(source)
    for name, digest in {
        "bun": "421d2f9256980c4cdae5aa3bb272d7f32695919f2af8c5533bf954ca643a6b26",
        "blood": "88f064d327e07dbcc1822f3bf58412f843283237ea2c6633037d95ff7b5974e6",
    }.items():
        code = parts[name].encode()
        check(sha(code) == digest, f"unrecognized {name} reference")
        if name == "bun":
            code += b'\nimport {resolve} from "node:path"\nconst bunGraph = (_, graph) => graph\nexport {runBatches}\n'
        (work / f"{name}.ts").write_bytes(code)
    shutil.copyfile(HERE / "opencode_saved_contract.ts", work / "reference.ts")


def build(work):
    (work / "workspace.blood").write_text('Workspace { members: ["packages/*"], toolchain: "0.0.30" }\n')
    lib = work / "packages/scoring"
    app = work / "packages/contract"
    for root in (lib, app):
        (root / "src").mkdir(parents=True)
    for name in ("scoring.blood", "scoring_paths.blood", "scoring_history.blood", "text.blood"):
        shutil.copyfile(CI / "src" / name, lib / "src" / name)
    (lib / "package.blood").write_text('Package { name: "scoring", caps: [] }\n')
    shutil.copyfile(HERE / "opencode_saved_contract.blood.in", app / "src/main.blood")
    (app / "package.blood").write_text("""Package {
    name: "contract"
    entry: "contract.main"
    caps: [.Stdio]
    deps: [Dep { name: "scoring" }]
}
""")
    subprocess.run(["blood", "lint", "packages/contract/src"], cwd=work, check=True, timeout=60,
                   stdout=subprocess.DEVNULL)
    binary = work / "contract"
    subprocess.run(["blood", "build", "--offline", "contract.main", "--dev", "-o", str(binary)],
                   cwd=work, check=True, timeout=180, stdout=subprocess.DEVNULL)
    return binary


def only(row, *keys):
    return {k: row[k] for k in keys}


def inputs(bun, suite):
    scope = suite["opencode"]
    change = suite["evidence"]["change"]
    check((bun["commit"], bun["base"]) == ("025b02e3367c01a4de32f6bcf8242af75e1123e2",
                                          "89dabb2182e3c1d0c6db460d43a7e27b9a978121"), "expected #77775")
    check((change["commit"], scope["base"]) == ("773da6773e0afe1ce06f5c46f338efd1a74a910d",
                                                "36d27782012a437743087f1b07b4b54719802967"), "expected #77922")
    tests = [only(row, "file", "project", "distance") for row in bun["decisions"]]
    candidates = [dict(file=row["target"], project=row["project"], distance=row["graphDistance"])
                  for row in change["candidates"]]
    # Only identifiers, ownership, distances and edits are pinned here, never
    # the model's outputs, selected set, completion times or process outcomes.
    check(sha(encode([bun["changed"], tests])) ==
          "2374d418aff2ec9002f1f8f5d75e5c1d0da40184529aecd3d067aea043c7cd85", "changed Bun graph")
    check(sha(encode([change["files"], candidates])) ==
          "6c583eeae6a7d7e5f4e4326d57fe264e9714404c2ffd0ebf39272c90444aa4ec", "changed Blood graph")
    check(bun["runner"] == "Bun" and bun["disabled"] is False and bun["threshold"] == 0.009109759700355323
          and bun["scoredAtMs"] == 1798784243054, "expected original scoring configuration")
    check(suite["evidence"]["schema"] == "smithers.blood.v1" and change["at"] == 1798786981000,
          "expected original Blood change")
    check(len(tests) == 1320 and len(candidates) == 465, "wrong candidate count")
    check(all((row["distance"] == 0) == (row["file"] in bun["changed"]) for row in tests), "wrong direct edit")
    # Reconstruct the complete pre-dispatch shape from the pinned inputs.
    # No result, definition, trace or unrecognized key reaches the oracle.
    units = []
    for row in change["candidates"]:
        d = row["graphDistance"]
        edited = row["target"].split("#")[0] in change["files"]
        expected = dict(directInputMatch=edited, affectedInputRatio=int(edited), conservativeSelection=False,
                        importReachable=d >= 0, importDistance=d, symbolOverlapRatio=0, affectedTestFiles=int(d >= 0),
                        affectedTestFileRatio=int(d >= 0), exportedSignatureChange=False, runtimeBodyChange=False,
                        typeOnlyChange=False, commentOnlyChange=False, hasOpenImport=False, unitGranularity=True)
        unit = dict(target=row["target"], project=row["project"], graphDistance=d, rule="blood:test",
                    mandatory=edited, testCount=1, impact=expected)
        check(edited == (d == 0) and row == unit and row["mandatory"] is edited, "unexpected candidate impact")
        units.append(unit)
    header = dict(tests=tests, commit=bun["commit"], at=bun["scoredAtMs"], changed=bun["changed"],
                  threshold=bun["threshold"])
    model = (CI / "models/opencode-model.json").read_bytes()
    check(sha(model) == MODEL, "unrecognized model")
    js = dict(model=json.loads(model), bun=header, suite=dict(only(change, "files", "commit", "at"), candidates=units))
    blood = dict(model=model.decode(), tests=tests, at=header["at"], changed=bun["changed"],
                 paths=change["files"], suite=candidates)
    return js, blood


def compare_scores(scores, reference, label):
    check(len(scores) == len(reference), f"{label} count differs")
    for i, score in enumerate(scores):
        check(type(score) in (float, int) and 0 <= score <= 1 and
              math.isclose(score, reference[i], rel_tol=0, abs_tol=1e-12), f"{label} mismatch at {i}")
    return max(abs(x - y) for x, y in zip(scores, reference))


def compare_rows(rows, expected, label, field="score"):
    # All non-score fields, row order and JSON types are exact.
    def static(row):
        return encode(sorted((k, v) for k, v in row.items() if k != field))
    check([static(row) for row in rows] == [static(row) for row in expected], f"{label} rows differ")
    return compare_scores([row[field] for row in rows], [row[field] for row in expected], label)


def verify_plan(bun, oracle):
    plan = oracle["plan"]
    for key in ("commit", "classifier", "threshold", "selected", "total"):
        check(bun[key] == plan[key], f"{key} mismatch")
    check((plan["selected"], plan["total"]) == (5, 1320), "wrong selection")
    compare_rows(bun["decisions"], plan["decisions"], "saved Bun")
    for row in bun["decisions"]:
        check((row["distance"] == 0 or row["score"] >= plan["threshold"]) is row["run"],
              "wrong side of cutoff")
    result = bun["result"]
    check([only(r, "project", "files") for r in result["batches"]] == oracle["batches"], "wrong batch")
    heads = bun["factory"]["heads"]
    check(bun["factory"]["status"] == "speculative" and len(result["batches"]) == 1
          and result["batches"][0]["exitCode"] == bun["exitCode"] == 0
          and result["failed"] is False and bun.get("audit") is None and heads["safeHead"] is None
          and heads["unsafeHead"] == heads["pending"] == bun["commit"], "unexpected Bun execution state")


def verify_suite(suite, oracle):
    scope = suite["opencode"]
    check(suite["classifier"] == "structural-prior" and scope["packageRoot"] == "packages/ai-blood"
          and scope["sourceFiles"] == 62 and scope["safeHead"] is None
          and scope["native"] == dict(executed=465, passed=465, failed=0, failures=[]), "wrong suite state")
    distances = {r["target"]: r["graphDistance"] for r in suite["evidence"]["change"]["candidates"]}
    # The host ranks ties by target. Even unreachable units are retained.
    ordered = sorted(oracle["tests"], key=lambda r: (-r["score"], r["target"]))
    decisions, projected = [], []
    for row in ordered:
        d = distances[row["target"]]
        reason = "edited" if d == 0 else "reachable" if d > 0 else "retained"
        decisions.append(dict(target=row["target"], probability=row["score"], mandatory=d == 0, decision="run"))
        projected.append(dict(row, distance=d, mandatory=d == 0, status="passed", reason=reason))
    compare_rows(suite["decisions"], decisions, "saved Blood", "probability")
    return projected


def controls(bun, suite, oracle):
    # These are controls on the verifier. A report reader alone can faithfully
    # repeat a plausible tampered score or a wrong but same-sized batch.
    def rejects(call, reason):
        try:
            call()
        except ValueError as exc:
            if reason in str(exc):
                return
            raise
        raise ValueError(f"negative control accepted: {reason}")

    copy = deepcopy(bun)
    copy["decisions"][0]["score"] /= 2  # Still below cutoff, same selection.
    rejects(lambda: verify_plan(copy, oracle), "saved Bun mismatch")
    copy = deepcopy(bun)
    group = copy["result"]["batches"][0]["files"]
    group[0] = group[1]
    rejects(lambda: verify_plan(copy, oracle), "wrong batch")
    copy = deepcopy(suite)
    copy["decisions"][0], copy["decisions"][1] = copy["decisions"][1], copy["decisions"][0]
    rejects(lambda: verify_suite(copy, oracle), "saved Blood rows differ")
    copy = deepcopy(suite)
    row = next(c for c in copy["evidence"]["change"]["candidates"] if c["graphDistance"] == 1)
    row["graphDistance"] = row["impact"]["importDistance"] = 2
    rejects(lambda: inputs(bun, copy), "changed Blood graph")


def projections(run, cli, provider, work, raw, bun, suite, oracle, tests):
    def query(source, program, include=False):
        args = [cli, "codemode", "--report", work / source, "--runtime", provider, "--code", program]
        reply = run(args + (["--include-excluded"] if include else []))
        check(reply["ok"] is True and not reply.get("truncated"), "invalid Code Mode response")
        return reply["value"]

    def pages(tool, expected, include=False):
        file = tool != "tests"
        source = "bun.json" if file else "suite.json"
        lookup = "explain({file:last.file})" if file else "test({target:last.target})"
        # A non-dividing page length exercises partial pages and trailing
        # lookups. Only numbers and static names become guest source.
        for offset in range(0, len(expected), 97):
            program = (f"const page = await tools.ci.{tool}({{offset:{offset},limit:97}}); "
                       f"const last = page[page.length - 1]; return [page, await tools.ci.{lookup}]")
            page, last = query(source, program, include)
            rows = expected[offset:offset + 97]
            compare_rows(page, rows, f"{tool} at {offset}")
            detail = dict(rows[-1], run=tool == "selected") if file else rows[-1]
            compare_rows([last], [detail], f"{tool} lookup at {offset}")
        check(query(source, f"return await tools.ci.{tool}({{offset:{len(expected)}}})", include) == [],
              f"extra {tool} rows")

    summary = "return await tools.ci.summary({})"
    check(query("bun.json", summary) == only(bun, "commit", "base", "selected", "total"), "wrong Bun summary")
    check(query("suite.json", summary) == dict(commit=suite["evidence"]["change"]["commit"],
          base=suite["opencode"]["base"], total=465, packageRoot="packages/ai-blood", sourceFiles=62,
          executed=465, passed=465, failed=0), "wrong suite summary")
    for selected in (True, False):
        rows = [only(d, "file", "project", "distance", "score", "reason")
                for d in oracle["plan"]["decisions"] if d["run"] is selected]
        pages("selected" if selected else "excluded", rows, not selected)
    pages("tests", tests)

    coverage = run([cli, "opencode", "coverage"], raw, status=3)
    check(coverage["schema"] == "smithers.opencode.coverage.v1" and coverage["remaining"] == 1315
          and coverage["audited"] == 0 and coverage["selected"] == 5 and coverage["total"] == 1320
          and coverage["falseGreen"] is coverage["safeHead"] is None and coverage["exitCode"] == 3
          and coverage["selectionFailed"] is coverage["auditFailed"] is False, "wrong coverage boundary")
    compare_rows(coverage["decisions"], oracle["plan"]["decisions"], "coverage")
    (work / "coverage.json").write_bytes(encode(coverage))
    program = """
        const file = "packages/ai/test/adapter.test.ts"
        const selected = await tools.ci.selected({})
        const histories = []
        for (const row of selected) histories.push(await tools.ci.history({file:row.file}))
        return [await tools.ci.explain({file}), await tools.ci.history({file}), histories, await tools.ci.batches({})]
    """
    batch = oracle["batches"][0]
    attempts = [dict(report=1, phase="selected", project=batch["project"], batchSize=len(batch["files"]), exitCode=0)]
    for include in (False, True):
        detail, history, histories, batches = query("coverage.json", program, include)
        check(batches == attempts and histories == [attempts] * 5, "missing selected attempt")
        if include:
            check(history == [], "pending exclusion recorded as executed")
            compare_rows([detail], oracle["plan"]["decisions"][:1], "visible skipped file")
        else:
            check(detail is history is None, "hidden exclusion visible")


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate JSON member")
    return obj


def main(cli, provider, source, files, suite_file):
    check((provider / "provider.mjs").read_bytes() == (CI.parent / "codemode/provider/provider.mjs").read_bytes(),
          "expected matching installed Code Mode provider")
    check(max(files.stat().st_size, suite_file.stat().st_size) <= 16 * 1024 * 1024, "oversized report")
    raw, raw_suite = files.read_bytes(), suite_file.read_bytes()
    bun, suite = [json.loads(data, object_pairs_hook=unique) for data in (raw, raw_suite)]
    js, blood = inputs(bun, suite)
    with tempfile.TemporaryDirectory(prefix="opencode-contract-") as temp:
        work = Path(temp).resolve()
        references(source, work)
        binary = build(work)
        (work / "bun.json").write_bytes(raw)
        (work / "suite.json").write_bytes(raw_suite)
        runtime = Path(shutil.which("bun")).resolve(strict=True)

        def run(args, data=b"", status=0):
            done = subprocess.run(args, input=data, cwd=work, capture_output=True, timeout=30, env={
                "HOME": str(work), "TMPDIR": str(work), "PATH": str(runtime.parent) + os.pathsep + os.defpath,
                "BUN_RUNTIME_TRANSPILER_CACHE_PATH": "0"})
            check(done.returncode == status, f"{Path(args[0]).name} exited {done.returncode}, expected {status}")
            return json.loads(done.stdout, object_pairs_hook=unique)

        oracle = run([runtime, "--no-install", "--no-env-file", "--no-addons", "reference.ts"], encode(js))
        native = run([binary], encode(blood))
        check(oracle["disabled"]["selected"] == 1320 and oracle["disabled"]["classifier"] == "structural-prior",
              "unexpected disabled selection")
        verify_plan(bun, oracle)
        tests = verify_suite(suite, oracle)
        controls(bun, suite, oracle)
        for label, rows in [("trained", oracle["plan"]["decisions"]),
                            ("disabled", oracle["disabled"]["decisions"]), ("suite", oracle["tests"])]:
            error = compare_scores(native[label], [row["score"] for row in rows], label)
            print(f"{label}: {len(rows)} native vs TypeScript, max absolute difference {error:.6g}", flush=True)
        # Numeric tolerance cannot excuse a changed threshold result or tie order.
        for score, decision in zip(native["trained"], bun["decisions"]):
            check((decision["distance"] == 0 or score >= bun["threshold"]) is decision["run"],
                  "native score crossed the threshold")
        ranked = sorted(zip(native["suite"], oracle["tests"]), key=lambda pair: (-pair[0], pair[1]["target"]))
        check([r["target"] for _, r in ranked] == [r["target"] for r in tests], "native ranking changed")
        projections(run, cli, provider, work, raw, bun, suite, oracle, tests)
    print("77775:", sha(raw), "5 selected, 1315 pending, coverage exit 3, no safe head")
    print("77922:", sha(raw_suite), "465 ranked, 465 recorded passes, no safe head")
    print("All Code Mode rows matched. Four negative controls rejected.")


if __name__ == "__main__":
    if len(sys.argv) != 6:
        raise SystemExit(__doc__)
    main(*(Path(arg).resolve(strict=True) for arg in sys.argv[1:]))
