"""Move a verified pure plan into the native workflow entry point."""
import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def call(args, document=None, *, error=None):
    proc = subprocess.run([binary, *args], input=json.dumps(document).encode() if document is not None else None,
                          capture_output=True, timeout=30)
    if error is not None:
        assert proc.returncode == 1 and not proc.stdout and proc.stderr == error.encode() + b"\n", proc
        return
    assert proc.returncode == 0 and not proc.stderr, proc
    return json.loads(proc.stdout)


def literal(value):
    return {"_tag": "Literal", "value": value}


def ref(source, *path):
    return {"_tag": "Ref", "from": source, "path": list(path)}


def slot(index, *path):
    return {"_tag": "PlannedInput", "input": index, "path": list(path)}


def entry(id_, tag, inputs=(), **body):
    return {"id": id_, "kind": "step", "priority": 0,
            "material": {"version": "flows/key-material/v2", "kind": "sealed", "body": {"_tag": tag, **body},
                         "inputs": list(inputs), "layers": [], "capabilities": []},
            "effects": {"reads": [], "writes": [], "boundaryMode": "expected"}}


source = {"planId": "pure", "flow": "PureFlow", "nodes": [
    entry("root.flow.andThen", "Succeed", [literal({"x": "雪🚀", "y": None})]),
    entry("root.flow.then.all.__proto__", "Succeed", [literal(slot(0, "x")), ref("root.flow.andThen", "x")]),
    entry("root.flow.then.all.z", "Succeed",
          [literal({"array": [slot(0, "y"), 5], "\\": slot(1, "x")}),
           ref("root.flow.andThen", "x"), ref("root.flow.andThen", "y")]),
    entry("root.flow.then", "All", [ref("root.flow.then.all.__proto__"), ref("root.flow.then.all.z")],
          members=["__proto__", "z"]),
    entry("root.flow", "AndThen", [ref("root.flow.andThen"), ref("root.flow.then")], static=True),
    entry("root", "FlowCall", [literal({}), ref("root.flow")], mode="inline"),
]}
# Graph.payloadInputs visits object keys in UTF-16 order; the backslash key
# comes before array, even though the input object was authored in reverse order.
value = source["nodes"][2]["material"]["inputs"][0]["value"]
value["\\"] = slot(0, "x")
value["array"][0] = slot(1, "y")
plan = call(["plan", "compile"], source)
projected = call(["plan", "workflow"], plan)
assert projected["planId"] == source["planId"] and projected["planDigest"] == plan["digest"]
assert projected["resultNode"] == "root"
assert projected["definition"]["steps"][1]["inputFrom"] == {"from": "root.flow.andThen", "path": ["x"]}
assert projected["definition"]["steps"][2]["inputBindings"] == [
    {"at": ["\\"], "from": "root.flow.andThen", "path": ["x"]},
    {"at": ["array", "0"], "from": "root.flow.andThen", "path": ["y"]},
]
with tempfile.TemporaryDirectory(prefix="blood-pure-plan-") as tmp:
    folder = Path(tmp)
    db = folder / "state.sqlite"
    call(["database", "migrate", "--state", db, "--json"])
    call(["plan", "record", "--state", db, "--json"], {"plan": plan, "createdAtMs": 0})
    assert call(["plan", "workflow"], call(["plan", "get", "pure", "--state", db, "--json"])) == projected
    run = {"runId": "portable", "hostId": "lowering", "definition": projected["definition"]}
    drive = ["workflow-example", db, folder]
    got = call(drive, run)
    assert got["outputs"][-1] == {"id": "root", "value": {"__proto__": "雪🚀", "z": {"array": [None, 5], "\\": "雪🚀"}}}
    assert call(drive, {"runId": run["runId"], "hostId": run["hostId"]}) == got
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT count(*) FROM flows_attempts").fetchone() == (0,)

bad = copy.deepcopy(plan)
bad["nodes"][0]["material"]["inputs"][0]["value"]["x"] = "forged"
call(["plan", "workflow"], bad, error="invalid_plan node_key")

def compile_case(nodes):
    return call(["plan", "compile"], {**source, "nodes": nodes})


bad = copy.deepcopy(source["nodes"])
bad[2]["material"]["inputs"][0]["value"]["\\"] = slot(1, "x")
call(["plan", "workflow"], compile_case(bad), error="unsupported_workflow_payload")
bad = copy.deepcopy(source["nodes"])
bad[2]["material"]["inputs"][0]["value"]["\\"] = slot(0, "y")
call(["plan", "workflow"], compile_case(bad), error="unsupported_workflow_payload")
bad = copy.deepcopy(source["nodes"])
bad[2]["material"]["inputs"][0]["value"]["array"][0] = None
call(["plan", "workflow"], compile_case(bad), error="unsupported_workflow_payload")
bad = copy.deepcopy(source["nodes"])
bad[0]["effects"]["writes"] = ["output.txt"]
call(["plan", "workflow"], compile_case(bad), error="unsupported_workflow_node")
bad = copy.deepcopy(source["nodes"])
bad[0]["material"]["capabilities"] = ["exec"]
call(["plan", "workflow"], compile_case(bad), error="unsupported_workflow_node")
call(["plan", "workflow"], compile_case([entry("root", "ActionCall", [literal(None)], action="echo-input")]),
     error="unsupported_workflow_node")
call(["plan", "workflow"], compile_case([entry("root", "FlowCall", [literal(None)], mode="child")]),
     error="unsupported_workflow_node")
call(["plan", "workflow"], compile_case([entry("unrelated", "Succeed", [literal(0)]), *source["nodes"]]),
     error="disconnected_workflow_plan")
assert call(["plan", "workflow", "any"], compile_case([entry("any", "Succeed", [literal(None)])]))["resultNode"] == "any"
print("Verified pure plans projected into durable workflows and refused forged, disconnected, effectful, and ambiguous plans.")
