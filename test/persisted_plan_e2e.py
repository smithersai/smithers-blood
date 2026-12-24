"""Verify a compiled plan and read a single SQLite plan snapshot through the CLI."""

import copy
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

for value, issue in (
    ({**advanced, "baseDigest": advanced["digest"]}, "approval"),
    ({**advanced, "nodes": [child, root]}, "reference"),
    ({**advanced, "nodes": [root, {**child, "dependsOn": []}]}, "ordering"),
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

unsupported = copy.deepcopy(base)
unsupported["nodes"][0]["material"]["layers"].append("compilé")
call(["plan", "verify"], unsupported, error="unsupported_plan")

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

print("Persisted plan verified independent digest vectors, graph integrity, WAL snapshot, and corrupt rows.")
