"""Test round identity and reopening the same handoff against the pinned store schema."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
fixtures = Path(__file__).with_name("fixtures")
seed = 71411
safe = 9007199254740991


def command(args, value):
    return subprocess.run([binary, *args], input=json.dumps(value, ensure_ascii=False).encode(), capture_output=True, timeout=20)


def round_call(verb, request):
    result = command(("rounds", verb), request)
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def execution_id(root, ordinal):
    if ordinal == 0:
        return root
    framed = json.dumps(["flow-round/v2", root, ordinal], ensure_ascii=False, separators=(",", ":"))
    return sha256(framed.encode()).hexdigest()


rng = Random(seed)
alphabet = list("abcdef九雪🚀定/\"\\[\n\x00😀𐀀")
for index in range(64):
    root = "".join(rng.choices(alphabet, k=rng.randrange(1, 50)))
    ordinal = (0, 1, safe, rng.randrange(1, safe))[index % 4]
    current = {"rootExecutionId": root, "ordinal": ordinal}
    assert round_call("id", current) == {"executionId": execution_id(root, ordinal)}, (seed, index)
    if ordinal < safe:
        assert round_call("next", {"round": current, "flowName": "fixture"}) == {
            "round": {**current, "ordinal": ordinal + 1}, "executionId": execution_id(root, ordinal + 1),
        }

for request in (
    {"round": {"rootExecutionId": "r", "ordinal": safe}, "flowName": "fixture"},
    {"round": {"rootExecutionId": "r", "ordinal": 0}, "flowName": "fixture", "maxRounds": 0},
    {"round": {"rootExecutionId": "r", "ordinal": 0}, "flowName": "fixture", "maxRounds": safe + 1},
    {"round": {"rootExecutionId": "r", "ordinal": 0}, "flowName": "fixture", "maxRounds": None},
    {"round": {"rootExecutionId": "r", "ordinal": 1.25}, "flowName": "fixture"},
    {"round": {"rootExecutionId": "", "ordinal": 0}, "flowName": "fixture"},
):
    invalid = command(("rounds", "next"), request)
    assert invalid.returncode == 1 and not invalid.stdout and invalid.stderr.strip() == b"invalid_round", invalid
refused = command(("rounds", "next"), {"round": {"rootExecutionId": "root-雪", "ordinal": 2},
                                       "flowName": "fixture", "maxRounds": 3})
assert refused.returncode == 1 and not refused.stdout, refused
assert json.loads(refused.stderr) == {"code": "max_rounds_exceeded", "flowName": "fixture", "lineageId": "root-雪",
                                     "roundOrdinal": 3, "maxRounds": 3}
assert round_call("id", {"rootExecutionId": "root-雪", "ordinal": 1.0}) == {"executionId": execution_id("root-雪", 1)}
assert round_call("next", {"round": {"rootExecutionId": "root-雪", "ordinal": 1e0}, "flowName": "fixture", "maxRounds": 3.0}) == {
    "round": {"rootExecutionId": "root-雪", "ordinal": 2}, "executionId": execution_id("root-雪", 2),
}

with tempfile.TemporaryDirectory(prefix="smithers-round-handoff-") as directory:
    db = Path(directory).resolve() / "engine.sqlite"
    root = "round-fixture-🚀"
    with closing(sqlite3.connect(db)) as peer:
        for fixture in ("run_store_v1001.sql", "run_store_v1003.sql"):
            peer.executescript((fixtures / fixture).read_text())
        cli = ("--state", db, "--json")
        assert command(("runs", "create", root, *cli), {}).returncode == 0
        current = {"rootExecutionId": root, "ordinal": 0}

        def recover_handoff(_):
            planned = round_call("next", {"round": current, "flowName": "fixture", "maxRounds": 2})
            return command(("runs", "create", planned["executionId"], *cli,
                            "--parent", root, "--lineage", root, "--round", str(planned["round"]["ordinal"])),
                           {"flowName": "fixture"})

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(recover_handoff, range(12)))
        assert [result.returncode for result in results].count(0) == 1, results
        persisted = peer.execute("SELECT run_id, parent_run_id, lineage_id, round_ordinal FROM flows_runs WHERE run_id <> ?",
                                 (root,)).fetchall()
        assert persisted == [(execution_id(root, 1), root, root, 1)], persisted

print(f"Round identities passed durable restart and handoff contention checks, with 64 generated IDs (seed {seed}).")
