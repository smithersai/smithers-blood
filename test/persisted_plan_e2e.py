"""Verify a compiled plan and read a single SQLite plan snapshot through the CLI."""

import copy
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
version = "flows/key-material/v2"
effects = {"reads": [], "writes": [], "boundaryMode": "expected"}
empty = {}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def key(value):
    return "key1_" + sha256(canonical(value).encode()).hexdigest()


def approval(plan, nodes):
    fields = ("id", "kind", "key", "dependsOn", "conflicts", "effects", "strategy", "runtime", "priority")
    return key({"kind": "content", "body": {"kind": "plan", "planId": plan["planId"], "flow": plan["flow"]},
                "inputs": {"nodes": {"kind": "literal", "value": [
                    {field: node[field] for field in fields} for node in nodes
                ]}}, "layers": [], "capabilities": empty})


def node(label, tier, material_inputs, resolved_inputs, dependencies, generation=0):
    body = {"value": "κόσμος"}
    layers, capabilities = ["run", "compile", "run"], ["write", "read", "write"]
    resolved_key = key({
        "kind": "content" if tier == "sealed" else "plan-declaration",
        **({} if tier == "sealed" else {"tier": tier}),
        "body": {"version": version, "declaration": body, "effects": effects},
        "inputs": dict(enumerate(resolved_inputs)),
        "layers": sorted(set(layers)), "capabilities": {"declared": sorted(set(capabilities))},
    })
    return {"id": label, "kind": "step", "key": resolved_key, "material": {
        "version": version, "kind": tier, "body": body, "inputs": material_inputs,
        "layers": layers, "capabilities": capabilities, "effects": effects,
    }, "effects": effects, "dependsOn": dependencies, "conflicts": [],
        "strategy": "serialize", "runtime": "delay-rebase", "priority": -1, "generation": generation}


def call(args, value=None, *, error=None):
    result = subprocess.run([binary, *args], input=canonical(value).encode() if value is not None else None,
                            capture_output=True, timeout=20)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


root = node("root", "sealed", [
    {"_tag": "Literal"}, {"_tag": "Literal", "value": None},
], [{"kind": "literal"}, {"kind": "literal", "value": None}], [])
child = node("child", "irreversible", [
    {"_tag": "Ref", "from": "root", "path": ["result"]},
    {"_tag": "Pending", "from": "root"},
], [
    {"kind": "digest", "digest": root["key"], "reference": "ref-projected", "path": ["result"]},
    {"kind": "digest", "digest": root["key"], "reference": "pending"},
], ["root"], 1)

base = {"planId": "plan/seed", "flow": "MigrationWorkflow", "generation": 0, "nodes": [root]}
base["baseDigest"] = base["digest"] = approval(base, base["nodes"])
advanced = {**base, "generation": 1, "nodes": [root, child]}
advanced["digest"] = approval(advanced, advanced["nodes"])
assert call(["plan", "verify"], base) == base
assert call(["plan", "verify"], advanced) == advanced

def draft(node_):
    return {key_: copy.deepcopy(node_[key_]) for key_ in ("id", "kind", "priority", "material", "effects")}


assert call(["plan", "compile"], {"planId": base["planId"], "flow": base["flow"], "nodes": [draft(root)]}) == base
assert call(["plan", "elaborate"], {"plan": base, "nodes": [draft(child)]}) == advanced
assert call(["plan", "elaborate"], {"plan": advanced, "nodes": []}) == advanced

left = draft(root)
left["id"] = "left"
right = draft(root)
right["id"] = "right"
joined = draft(child)
joined["material"]["inputs"] = [{"_tag": "Pending", "from": "right"}, {"_tag": "Ref", "from": "left", "path": []}]
separate = draft(root)
separate["id"] = "unrelated"
source = {"planId": "draft-order", "flow": "DraftOrder", "nodes": [joined, separate, left, right]}
compiled = call(["plan", "compile"], source)
assert [item["id"] for item in compiled["nodes"]] == ["right", "left", "child", "unrelated"]
assert call(["plan", "verify"], compiled) == compiled
cycle = copy.deepcopy(source)
cycle["nodes"][-1]["material"]["inputs"] = [{"_tag": "Pending", "from": "child"}]
call(["plan", "compile"], cycle, error="cycle")
unknown = {**source, "nodes": [joined]}
call(["plan", "compile"], unknown, error="unknown_dependency")
duplicate = {**source, "nodes": [left, left]}
call(["plan", "compile"], duplicate, error="duplicate_node")
call(["plan", "elaborate"], {"plan": base, "nodes": [draft(root)]}, error="duplicate_node")

def file_draft(label, *, reads=(), writes=(), removes=(), strategy="serialize"):
    shape = draft(root)
    shape["id"] = label
    shape["conflictStrategy"] = strategy
    shape["effects"] = {"reads": list(reads), "writes": list(writes), "removes": list(removes), "boundaryMode": "hard"}
    return shape


producer = file_draft("first", writes=("src\\Value",))
secondary = file_draft("second", removes=("SRC/value",))
consumer = file_draft("read", reads=("src/value",))
effects_source = {"planId": "file-effects", "flow": "FileEffects", "nodes": [producer, secondary, consumer]}
effects_plan = call(["plan", "compile"], effects_source)
first, second, read = effects_plan["nodes"]
assert first["dependsOn"] == [] and second["dependsOn"] == ["first"]
assert read["dependsOn"] == ["first", "second"]
assert second["conflicts"] == [
    {"with": "first", "paths": ["src\\Value"], "strategy": "serialize", "runtime": "delay-rebase"},
]
assert call(["plan", "verify"], effects_plan) == effects_plan
forged = copy.deepcopy(effects_plan)
forged["nodes"][1]["conflicts"].clear()
forged["digest"] = forged["baseDigest"] = approval(forged, forged["nodes"])
call(["plan", "verify"], forged, error="invalid_plan effects")

lane = file_draft("second", writes=("src/value",), strategy="lane")
independent = call(["plan", "compile"], {**effects_source, "nodes": [producer, lane]})
assert independent["nodes"][1]["dependsOn"] == []
assert independent["nodes"][1]["conflicts"][0]["strategy"] == "lane"
refuse = {**lane, "conflictStrategy": "fail"}
call(["plan", "compile"], {**effects_source, "nodes": [producer, refuse]}, error="overlap_forbidden")
unsafe = file_draft("escape", reads=("src/../private",))
call(["plan", "compile"], {**effects_source, "nodes": [unsafe]}, error="invalid_plan effects")

frozen = call(["plan", "compile"], {**effects_source, "nodes": [producer]})
extension = call(["plan", "elaborate"], {"plan": frozen, "nodes": [secondary, consumer]})
assert extension["nodes"][0] == frozen["nodes"][0]
assert extension["nodes"][1]["conflicts"][0]["with"] == "first"
assert call(["plan", "verify"], extension) == extension

reader = file_draft("reader", reads=("src/value",), writes=("common",))
writer = file_draft("writer", writes=("src/value", "common"))
call(["plan", "compile"], {**effects_source, "nodes": [reader, writer]}, error="cycle")
writer["material"]["inputs"] = [{"_tag": "Pending", "from": "reader"}]
version_selected = call(["plan", "compile"], {**effects_source, "nodes": [reader, writer]})
assert version_selected["nodes"][0]["dependsOn"] == []
assert version_selected["nodes"][1]["dependsOn"] == ["reader"]

glob = {"_tag": "Glob", "include": ["src/*.ts", "src/**/value"], "exclude": ["src/ignore.ts"]}
reread = file_draft("reread", reads=({"_tag": "Filegroup", "name": "sources", "entries": [glob, "README.md"]},))
excluded = file_draft("excluded", writes=("SRC/ignore.ts",))
base_path = file_draft("base-path", writes=("src",))
tree = {"_tag": "TreeArtifact", "path": "Artifact"}
tree_writer = file_draft("tree", writes=({"_tag": "Filegroup", "name": "result", "entries": [tree]},))
descendant = file_draft("descendant", writes=("artifact/nested/value",))
structured = call(["plan", "compile"], {"planId": "structured", "flow": "StructuredOutputs",
    "nodes": [reread, excluded, base_path, tree_writer, descendant]})
assert structured["nodes"][0]["dependsOn"] == ["excluded", "tree"]
assert structured["nodes"][4]["dependsOn"] == ["tree"]
assert structured["nodes"][4]["conflicts"][0]["paths"] == ["Artifact"]
assert call(["plan", "verify"], structured) == structured

slash = file_draft("slash", reads=({"_tag": "Glob", "include": ["src/**"]},))
strict_glob = call(["plan", "compile"], {"planId": "trailing-glob", "flow": "TrailingGlob",
    "nodes": [slash, base_path]})
assert strict_glob["nodes"][0]["dependsOn"] == []
call(["plan", "compile"], {"planId": "invalid-read", "flow": "InvalidRead",
    "nodes": [file_draft("invalid", reads=(tree,))]}, error="invalid_plan effects")
invalid_group = {"_tag": "Filegroup", "name": "outer",
                 "entries": [{"_tag": "Filegroup", "name": "inner", "entries": ["data"]}]}
call(["plan", "compile"], {"planId": "nested-group", "flow": "InvalidGroup",
    "nodes": [file_draft("invalid", writes=(invalid_group,))]}, error="invalid_plan effects")

for value, issue in (
    ({**advanced, "baseDigest": advanced["digest"]}, "approval"),
    ({**advanced, "nodes": [child, root]}, "reference"),
    ({**advanced, "nodes": [root, {**child, "dependsOn": []}]}, "effects"),
    ({**advanced, "nodes": [root, {**child, "key": root["key"]}]}, "node_key"),
):
    call(["plan", "verify"], value, error=f"invalid_plan {issue}")

for field, value, issue in (
    ("nondeterministic", None, "material"),
    ("nondeterministic", False, "material"),
    ("body", {"other": 1}, "node_key"),
):
    corrupted = copy.deepcopy(advanced)
    corrupted["nodes"][0]["material"][field] = value
    call(["plan", "verify"], corrupted, error=f"invalid_plan {issue}")

unicode_source = {"planId": "unicode", "flow": "UnicodeInputs", "nodes": [draft(root)]}
unicode_source["nodes"][0]["material"]["layers"] = ["café", "cafe\u0301", "𐐨", "\ue000"]
unicode_a = call(["plan", "compile"], unicode_source)
unicode_source["nodes"][0]["material"]["layers"] = ["\ue000", "𐐨", "cafe\u0301"]
unicode_b = call(["plan", "compile"], unicode_source)
assert unicode_a["nodes"][0]["key"] == unicode_b["nodes"][0]["key"]
assert unicode_a["digest"] == unicode_b["digest"]
assert call(["plan", "verify"], unicode_b) == unicode_b

# Exact identities reserve duplicate keys before the FIFO move pass. Reference
# attribution follows the original ID even when two nodes exchange content.
def entry(label, payload, references=()):
    value = draft(root)
    value["id"] = label
    value["material"]["body"] = {"payload": payload}
    value["material"]["inputs"] = list(references)
    return value


refs = [{"_tag": "Pending", "from": "a"}, {"_tag": "Ref", "from": "a", "path": ["value"]}]
before_diff = call(["plan", "compile"], {"planId": "before", "flow": "Compare", "nodes": [
    entry("a", 1), entry("b", 2), entry("duplicate", 2), entry("unused", 2),
    entry("consumer", 3, refs), entry("gone", 4),
]})
after_diff = call(["plan", "compile"], {"planId": "after", "flow": "Compare", "nodes": [
    entry("moved", 2), entry("duplicate", 2), entry("a", 2), entry("b", 1),
    entry("consumer", 3, refs), entry("new", 5),
]})
report = call(["plan", "diff"], {"previous": before_diff, "next": after_diff})
assert report == {
    "added": ["new"], "removed": ["gone"],
    "unchanged": ["moved", "duplicate", "a", "b"],
    "rekeyed": [{"id": "consumer", "from": before_diff["nodes"][4]["key"],
                 "to": after_diff["nodes"][4]["key"], "changed": ["input[0]", "input[1]"]}],
}
fewer = call(["plan", "compile"], {"planId": "fewer", "flow": "Compare", "nodes": [
    entry("moved", 2), {**entry("duplicate", 2), "priority": 28},
]})
assert call(["plan", "diff"], {"previous": before_diff, "next": fewer}) == {
    "added": [], "removed": ["a", "unused", "consumer", "gone"],
    "unchanged": ["moved", "duplicate"], "rekeyed": [],
}
call(["plan", "diff"], {"previous": before_diff, "next": advanced}, error="invalid_plan envelope")
corrupted = copy.deepcopy(after_diff)
corrupted["nodes"][0]["material"]["body"]["payload"] = 500
call(["plan", "diff"], {"previous": before_diff, "next": corrupted}, error="invalid_plan node_key")

with tempfile.TemporaryDirectory(prefix="blood-persisted-plan-") as scratch:
    path = Path(scratch) / "plans.sqlite"
    get = ["plan", "get", base["planId"], "--state", path, "--json"]
    with sqlite3.connect(path) as writer:
        writer.executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE flows_plans (plan_id TEXT PRIMARY KEY, flow TEXT NOT NULL, generation INTEGER NOT NULL,
                base_digest TEXT NOT NULL, digest TEXT NOT NULL, created_at_ms INTEGER NOT NULL);
            CREATE TABLE flows_plan_nodes (plan_id TEXT NOT NULL, node_json TEXT NOT NULL,
                ordinal INTEGER NOT NULL, node_id TEXT NOT NULL, generation INTEGER NOT NULL,
                kind TEXT NOT NULL, key_digest TEXT NOT NULL, PRIMARY KEY(plan_id, node_id));
            CREATE TABLE flows_plan_edges (plan_id TEXT NOT NULL, from_node TEXT NOT NULL, to_node TEXT NOT NULL);
            CREATE TABLE flows_migrations (migration_id INTEGER PRIMARY KEY);
            INSERT INTO flows_migrations VALUES (4001), (4002), (4003), (4004);
        """)
        assert call(get) is None
        writer.execute("INSERT INTO flows_plans VALUES (?, ?, 0, ?, ?, 0)",
                       (base["planId"], base["flow"], base["baseDigest"], base["digest"]))
        writer.execute("INSERT INTO flows_plan_nodes VALUES (?, ?, 0, ?, 0, ?, ?)",
                       (base["planId"], canonical(root), root["id"], root["kind"], root["key"]))
        writer.commit()
        assert call(get) == base

        writer.execute("UPDATE flows_plans SET digest=?, generation=1", (advanced["digest"],))
        writer.execute("INSERT INTO flows_plan_nodes VALUES (?, ?, 1, ?, 1, ?, ?)",
                       (base["planId"], canonical(child), child["id"], child["kind"], child["key"]))
        assert call(get) == base
        writer.commit()
        assert call(get) == advanced

        writer.execute("INSERT INTO flows_plan_edges VALUES (?, ?, ?)", (base["planId"], "child", "root"))
        writer.commit()
        assert call(get) == advanced

        writer.execute("UPDATE flows_plan_nodes SET key_digest=? WHERE ordinal=1", (root["key"],))
        writer.commit()
        call(get, error="decode_failed")
        writer.execute("UPDATE flows_plan_nodes SET key_digest=? WHERE ordinal=1", (child["key"],))
        writer.execute("UPDATE flows_plans SET digest=?", (root["key"],))
        writer.commit()
        call(get, error="decode_failed")

    written = {**base, "planId": "native-origin"}
    written["digest"] = written["baseDigest"] = approval(written, written["nodes"])
    next_plan = {**advanced, "planId": "native-origin", "baseDigest": written["baseDigest"]}
    next_plan["digest"] = approval(next_plan, next_plan["nodes"])
    next_id = ["plan", "get", "native-origin", "--state", path, "--json"]
    put_plan = ["plan", "record", "--state", path, "--json"]
    append_plan = ["plan", "append", "--state", path, "--json"]
    submitted = {"plan": written, "createdAtMs": 20}
    call(append_plan, next_plan, error="constraint")
    call(put_plan, {**submitted, "createdAtMs": 9007199254740992}, error="constraint")
    call(put_plan, {"plan": next_plan, "createdAtMs": 20}, error="invalid_plan ordering")
    with ThreadPoolExecutor(max_workers=4) as workers:
        receipts = list(workers.map(lambda _: call(put_plan, submitted)["_tag"], range(8)))
    assert receipts.count("Recorded") == 1 and receipts.count("ExistingSame") == 7, receipts
    assert call(next_id) == written

    with sqlite3.connect(path) as writer:
        writer.execute("""CREATE TRIGGER reject_plan_edge BEFORE INSERT ON flows_plan_edges
            WHEN NEW.plan_id='native-origin' BEGIN SELECT RAISE(ABORT,'fixture rejected edge'); END""")
    call(append_plan, next_plan, error="constraint")
    with sqlite3.connect(path) as reader:
        assert reader.execute("SELECT plan_id,digest,generation,created_at_ms FROM flows_plans WHERE plan_id=?",
                              ("native-origin",)).fetchone() == ("native-origin", written["digest"], 0, 20)
        assert reader.execute("SELECT node_id FROM flows_plan_nodes WHERE plan_id='native-origin'").fetchall() == [("root",)]
        reader.execute("DROP TRIGGER reject_plan_edge")
    assert call(next_id) == written

    other_node = node("another", "compensable", [], [], [], 1)
    alternate = {**next_plan, "nodes": [root, other_node]}
    alternate["digest"] = approval(alternate, alternate["nodes"])

    def race_append(candidate):
        return subprocess.run([binary, *append_plan], input=canonical(candidate).encode(),
                              capture_output=True, timeout=20)

    with ThreadPoolExecutor(max_workers=2) as workers:
        contenders = list(workers.map(race_append, [next_plan, alternate]))
    assert sorted(reply.returncode for reply in contenders) == [0, 1], contenders
    accepted = next_plan if contenders[0].returncode == 0 else alternate
    successful = next(reply for reply in contenders if reply.returncode == 0)
    refused = next(reply for reply in contenders if reply.returncode == 1)
    assert json.loads(successful.stdout) == {"_tag": "Appended", "generation": 1, "digest": accepted["digest"]}
    assert refused.stderr == b"constraint\n"
    assert call(next_id) == accepted
    assert call(put_plan, {**submitted, "createdAtMs": 200}) == {"_tag": "ExistingSame"}
    changed_base = {**written, "flow": "DifferentWorkflow"}
    changed_base["digest"] = changed_base["baseDigest"] = approval(changed_base, changed_base["nodes"])
    assert call(put_plan, {"plan": changed_base, "createdAtMs": 30}) == {
        "_tag": "Conflict", "digest": accepted["digest"],
    }
    call(append_plan, accepted, error="constraint")
    assert call(next_id) == accepted

print("Persisted plan passed digest verification, WAL snapshots, concurrent writes, rollback, and corrupt rows.")
