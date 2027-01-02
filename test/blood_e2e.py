"""Exercise a two-hop change, an unaffected sibling and a real VM assertion."""
from copy import deepcopy
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

cli = Path(sys.argv[1]).resolve()
# Blood 0.0.30 requires native execution for allocator checks and the VM
# for traces. Exercise both behaviors without changing the parent process.
trace_environment = {k: v for k, v in os.environ.items() if k not in ("BLOOD_RT_SCRUB", "BLOOD_RT_NOCACHE")}


def run(root, *args, status=0, request=None):
    result = subprocess.run(
        [cli, "predict", "blood", *args], cwd=root, capture_output=True,
        text=True, timeout=180, env=trace_environment, input=None if request is None else json.dumps(request),
    )
    assert result.returncode == status, (result.returncode, result.stderr)
    if status == 2:
        assert not result.stdout
        return
    report = json.loads(result.stdout)
    assert report["classifier"] == "structural-prior"
    assert all(row["decision"] == "run" for row in report["decisions"])
    return report


def compiler(root, *args, status=0):
    raw = subprocess.run(["blood", *args, "--json"], cwd=root, capture_output=True, timeout=120, env=trace_environment)
    assert raw.returncode == status, raw.returncode
    return json.loads(raw.stdout)


def verify_replay(root):
    # Obtain independent JSON reports from the actual pinned compiler. Only
    # the explicit negative probes below modify these in-memory records.
    name = "observer 雪🚀 # long"
    (root / "src" / "probe.blood").write_text(
        'pub fn probe() -> u8 { 0 }\n'
        'priv fn early(n: u64) -> u64 { if n > 0 { return 1 }; 0 }\n'
        f'test "{name}" {{\n'
        '    assert early(42) == 1\n'
        '    let n = 0u64\n'
        '    while n < 100 { n += 1 }\n'
        '    assert n == 100 && probe() == 0\n'
        '}\n'
        'test "probe sibling" { assert true }\n'
        'test "tail sibling" { let n = 0u64; while n < 100 { n += 1 }; assert n == 100 }\n'
        'test "long failure" { let n = 0u64; while n < 100 { n += 1 }; fail_in_helper(n) }\n'
        'priv fn fail_in_helper(n: u64) { assert n == 101 }\n'
        'test "stream: event/delta" { assert true }\n'
        'test "io send/recv round-trip" { assert true }\n'
        'test "src/group" { assert true }\n', encoding="utf-8",
    )
    # Slash-bearing test names occur in OpenCode's AI and worker packages.
    # An actual source directory can also shadow an exact workspace name.
    group = root / "src" / "group"
    group.mkdir()
    (group / "nested.blood").write_text('test "different" { assert true }\n')
    names = ["stream: event/delta", "io send/recv round-trip"]
    slashes = run(root, "collect", "slashes", "100", "--trace", names[0], "--trace", names[1], "--")
    assert [t["target"] for t in slashes["evidence"]["traces"]] == [f"src/probe.blood#{n}" for n in names]
    collision = compiler(root, "test", "--list", "--all-reaching", "src/group")
    assert [c["name"] for c in collision["choices"]] == ["different"]
    run(root, "collect", "shadow", "100", "--trace", names[0], "--trace", "src/group", "--", status=2)
    report = {
        "commit": "replay", "at": 100, "changed": ["src/limit.blood"],
        "check": compiler(root, "check"),
        "map": compiler(root, "map", "--outline", "--sig", "--all"),
        "listing": compiler(root, "test", "--list"),
        "reaching": compiler(root, "test", "--list", "--all-reaching", "src/limit.blood"),
        "traces": [compiler(root, "test", "--trace", test) for test in ("unrelated", name)],
    }
    plain = run(root, "analyze", request=report)
    short, long = plain["evidence"]["traces"]
    assert short["passed"] and not short["truncated"]
    assert long["target"] == f"src/probe.blood#{name}" and long["truncated"]
    source = report["traces"][1]["choices"][0]["observation"]
    assert long["events"] == source["events"] > len(long["history"]) == 256
    assert [(e["step"], e["symbol"]) for e in long["history"]] == [
        (e["step"], e["symbol"]) for e in source["history"]
    ]
    if "coverage" in long or os.getenv("REQUIRE_BLOOD_COVERAGE"):
        assert sum(f["events"] for f in long["coverage"]) == long["events"]
        early, = [f for f in long["coverage"] if f["symbol"] == "fixture:early"]
        assert all(e["symbol"] != early["symbol"] for e in long["history"])
        assert early["calls"] == 1
        assert {e["hits"] for e in early["edges"]} == {0, 1}
        test, = [f for f in long["coverage"] if f["symbol"] == "fixture:" + name]
        assert max(e["hits"] for e in test["edges"]) == 100
        assert sum(f["events"] for f in short["coverage"]) == len(short["history"])
        assert sum(e["hits"] for f in short["coverage"] for e in f["edges"]) == sum(
            e["kind"] == "Branch" for e in short["history"]
        )
    duplicate = deepcopy(report)
    duplicate["changed"] *= 3
    repeated = run(root, "analyze", request=duplicate)
    assert repeated["decisions"] == plain["decisions"] and repeated["evidence"] == plain["evidence"]

    # Use a real one-run profile of this workspace. Entry costs cannot
    # supply a per-test observation or change any test's score.
    profiled = deepcopy(report)
    profiled["profile"] = compiler(root, "profile", "probe", "--runs", "1", "--warmup", "0")
    observed = run(root, "analyze", request=profiled)
    assert observed["decisions"] == plain["decisions"]
    assert observed["evidence"]["profile"]["summary"]["runs"] == 1
    profiled["profile"]["summary"]["runs"] = 0
    run(root, "analyze", request=profiled, status=2)

    sibling = compiler(root, "test", "--trace", "probe sibling")["choices"][0]
    tail = compiler(root, "test", "--trace", "tail sibling")["choices"][0]["observation"]
    assert len(tail["history"]) == 256 and tail["events"] > 256
    for fault in ("swapped", "missing", "reordered", "outcome", "counts", "listing", "truncated",
                  "sibling_tail", "wrong_return", "cached", "partial_listing", "budget", "branch"):
        bad = deepcopy(report)
        trace = bad["traces"][0]
        choice = trace["choices"][0]
        obs = choice["observation"]
        if fault == "swapped":
            choice["observation"] = sibling["observation"]
        elif fault == "missing":
            obs["history"].pop()
        elif fault == "reordered":
            obs["history"].reverse()
        elif fault == "outcome":
            obs["stop"] = "Failed"
        elif fault == "counts":
            trace.update(passed=0, failed=1)
        elif fault == "listing":
            bad["listing"]["choices"][0]["observation"] = obs
        elif fault == "truncated":
            bad["traces"][1]["choices"][0]["observation"]["history"].pop()
        elif fault == "sibling_tail":
            bad["traces"][1]["choices"][0]["observation"] = tail
        elif fault == "wrong_return":
            returned = [e for e in obs["history"] if e["kind"] == "Return"]
            returned[-2]["symbol"] = "fixture:probe sibling"
        elif fault == "cached":
            choice["cached"] = True
        elif fault == "partial_listing":
            bad["listing"]["exclusions"] = [{"name": "omitted test"}]
        elif fault == "budget":
            obs["budget_reached"] = True
        elif fault == "branch":
            branch = next(e for e in obs["history"] if isinstance(e["kind"], dict) and "Branch" in e["kind"])
            branch["kind"] = "Branch"
        run(root, "analyze", request=bad, status=2)

    # A long assertion failure can retain the helper but lose the test call.
    # The frame below the wrapper still identifies the selected test.
    red = deepcopy(report)
    red["traces"] = [compiler(root, "test", "--trace", "long failure", status=1)]
    obs = red["traces"][0]["choices"][0]["observation"]
    assert obs["events"] > 256 and obs["frames"][-2]["symbol"] == "fixture:long failure"
    obs["frames"][-2]["locals"] = [{"name": "test", "value": "private fixture local"}]
    failed = run(root, "analyze", request=red, status=1)
    assert "private fixture local" not in json.dumps(failed)
    # V1 retains the passing test's return. The failed helper's identity
    # depended on frames which cannot be carried forward to the next run.
    for baseline, selected, expected in [(plain, name, 1.0), (failed, "long failure", 0.0)]:
        trace = next(t for t in baseline["evidence"]["traces"] if t["target"] == f"src/probe.blood#{selected}")
        assert trace["truncated"] and any(e["kind"] == "Call" for e in trace["history"])
        after = dict(report, commit="next", at=baseline["completedAt"] + 1, baseline=baseline, traces=[],
                     changed=["src/probe.blood"], reaching=compiler(root, "test", "--list", "--all-reaching", "src/probe.blood"))
        changed = run(root, "analyze", request=after)["evidence"]["change"]
        row = next(r for r in changed["candidates"] if r["target"] == trace["target"])
        assert row["impact"]["symbolOverlapRatio"] == expected

    obs["frames"][-2]["symbol"] = "fixture:probe sibling"
    run(root, "analyze", request=red, status=2)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    src = root / "src"
    src.mkdir()
    (root / "package.blood").write_text('Package { name: "fixture" }\n')
    (src / "limit.blood").write_text(
        "pub fn clamp(n: u64) -> u64 ensures { r => r <= 10 } {\n"
        "    if n > 10 { return 10 }\n"
        "    n\n"
        "}\n"
    )
    (src / "counter.blood").write_text("pub fn bump(mut n: u64) { n = clamp(n) + 1 }\n")
    tests = src / "tests.blood"
    tests.write_text(
        'test "clamped" {\n'
        "    let n: u64 = 4\n"
        "    bump(mut n)\n"
        "    assert(n == 5)\n"
        "    n = 12\n"
        "    bump(mut n)\n"
        "    assert(n == 11)\n"
        "}\n"
        'test "unrelated" { assert(6u64 * 7 == 42) }\n'
    )
    for flag in ("BLOOD_RT_SCRUB", "BLOOD_RT_NOCACHE"):
        incompatible = subprocess.run(
            [cli, "predict", "blood", "collect", "demo", "100", "--trace", "clamped", "--", "src/limit.blood"],
            cwd=root, capture_output=True, text=True, timeout=120, env={**trace_environment, flag: "1"},
        )
        assert incompatible.returncode == 2 and not incompatible.stdout
        assert "--trace requires the VM" in incompatible.stderr and flag in incompatible.stderr
    first = run(root, "collect", "demo", "100", "--trace", "clamped", "--", "src/limit.blood")
    evidence = first["evidence"]
    assert evidence["schema"] == "smithers.blood.v1"
    assert [row["graphDistance"] for row in evidence["change"]["candidates"]] == [2, -1]
    assert [row["target"] for row in first["decisions"]] == ["src/tests.blood#clamped", "src/tests.blood#unrelated"]
    assert math.isclose(first["decisions"][0]["probability"], 0.8640488096860843, abs_tol=1e-12)
    trace, = evidence["traces"]
    assert trace["passed"] and not trace["truncated"]
    calls = [e["symbol"] for e in trace["history"] if e["kind"] == "Call"]
    assert calls.count("fixture:clamp") == 2
    assert any(e["kind"] == "Branch" and e["block"] >= 0 for e in trace["history"])
    assert any(d["ensures"] for d in evidence["definitions"])

    (root / "prior.json").write_text(json.dumps(first))
    # Score a proposed edit using only the stored prior report and the two source trees.
    bench = Path(__file__).resolve().parents[1] / "bench"
    with tempfile.TemporaryDirectory() as proposal:
        new = Path(proposal)
        (new / "src").mkdir()
        for f in [root / "package.blood", *src.glob("*.blood")]:
            (new / f.relative_to(root)).write_bytes(f.read_bytes())
        (new / "src" / "limit.blood").write_text((src / "limit.blood").read_text().replace("return 10", "return 9"))
        payload = subprocess.check_output(
            [sys.executable, "-B", bench / "blood_matrix.py", bench / "blood" / "withTraces.json",
             root, new, root / "prior.json"], timeout=20)
        features, = json.loads(payload)["rows"]
        assert len(features) == 18 and features[15] == 1
        inferred = json.loads(subprocess.check_output([cli, "predict", "blood", "infer"], input=payload, timeout=20))
        probability, = inferred["probabilities"]
        assert 0 < probability < 1
        static = run(root, "collect", "static", "100", "--", "src/limit.blood")
        assert not static["evidence"]["traces"]
        (root / "static.json").write_text(json.dumps(static))
        request = subprocess.check_output(
            [sys.executable, "-B", bench / "blood_matrix.py", bench / "blood" / "rankedStatic.json",
             root, new, root / "static.json"], timeout=20)
        a, b = json.loads(request)["rows"]
        assert a[:2] == [1, 0.333333333] and b[:2] == [0, 0] and a[9:] == b[9:] == [0] * 9
        result = json.loads(subprocess.check_output([cli, "predict", "blood", "infer"], input=request, timeout=20))
        clamped, unrelated = result["probabilities"]
        assert 0 < unrelated < clamped < 1
    at = str(first["completedAt"] + 1)
    prior = ("--baseline", "prior.json", "--", "src/limit.blood")
    run(root, "collect", "demo", at, *prior, status=2)
    second = run(root, "collect", "next", at, *prior, "src/limit.blood")
    assert second["evidence"]["change"]["files"] == ["src/limit.blood"]
    assert second["evidence"]["traces"] == []
    assert second["evidence"]["change"]["candidates"][0]["impact"]["symbolOverlapRatio"] == 0.5
    assert math.isclose(second["decisions"][0]["probability"], 0.9502319704543605, abs_tol=1e-12)
    assert second["decisions"][1] == first["decisions"][1]

    fallback = run(root, "collect", "other", at, "--", "package.blood")
    assert all(row["mandatory"] for row in fallback["decisions"])
    run(root, "collect", "bad", at, "--trace", "unknown", "--", status=2)
    tests.write_text(tests.read_text().replace("n == 11", "n == 12"))
    failed = run(root, "collect", "red", at, "--trace", "clamped", "--", "src/tests.blood", status=1)
    assert not failed["evidence"]["traces"][0]["passed"]
    assert "assert(" not in json.dumps(failed)
    verify_replay(root)
    print("Blood evidence and cold-start scores verified")

subprocess.run([sys.executable, "-B", bench / "test_blood_benchmark.py", cli], check=True, timeout=90)
