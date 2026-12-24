"""Require a compiled host's version and declaration before dispatching an imported action."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()


def call(args, input_=None, *, error=None):
    result = subprocess.run([binary, *args], input=json.dumps(input_).encode() if input_ is not None else None,
                            capture_output=True, timeout=30)
    if error is not None:
        assert result.returncode == 1 and not result.stdout and result.stderr == error.encode() + b"\n", result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def schema(shape):
    return {"definitions": {}, "dialect": "draft-2020-12", "schema": shape}


def object_shape(field, shape):
    return {"type": "object", "properties": {field: shape}, "required": [field], "additionalProperties": False}


contract = {
    "payload": schema(object_shape("text", {"type": "string"})),
    "success": schema({"type": "integer"}),
    "error": schema(object_shape("_tag", {"type": "string", "enum": ["InvalidBuildInput"]})),
    "implementationVersion": "1",
}
digest = "key1_" + sha256(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
source = {"planId": "port-action", "flow": "PortAction", "nodes": [
    {"id": "root", "kind": "step", "priority": 0,
     "material": {"version": "flows/key-material/v2", "kind": "sealed", "layers": [], "capabilities": [],
                  "inputs": [{"_tag": "Literal", "value": {"text": "one\n雪\nthree"}}],
                  "body": {"_tag": "ActionCall", "action": "portable-count-lines", "tier": "sealed",
                           "declaration": contract}},
     "effects": {"reads": [], "writes": [], "boundaryMode": "expected"}},
]}


def translated(draft):
    return call(["plan", "workflow"], call(["plan", "compile"], draft))["definition"]


with tempfile.TemporaryDirectory(prefix="blood-action-contract-") as scratch:
    path = Path(scratch)
    db = path / "state.sqlite"
    call(["database", "migrate", "--state", db, "--json"])
    definition = translated(source)
    assert definition["steps"][0]["importedContract"] == {"version": "1", "digest": digest}
    drive = ["workflow-example", db, path]
    matched = {"runId": "matched", "hostId": "migration", "definition": definition}
    assert call(drive, matched) == {"status": "completed", "outputs": [{"id": "root", "value": 3}]}
    assert call(drive, {"runId": "matched", "hostId": "migration"}) == call(drive, matched)
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT run_id,attempt,state FROM flows_attempts").fetchall() == [("matched", 1, "succeeded")]

    for label in ("wrong-version", "wrong-schema", "unattested-host", "irreversible-host"):
        changed = copy.deepcopy(source)
        body = changed["nodes"][0]["material"]["body"]
        if label == "wrong-version":
            body["declaration"]["implementationVersion"] = "2"
        elif label == "wrong-schema":
            body["declaration"]["success"]["schema"]["type"] = "number"
        else:
            body["action"] = "count-lines" if label == "unattested-host" else "publish-summary"
        request = {"runId": label, "hostId": "migration", "definition": translated(changed)}
        call(drive, request, error="action_contract_mismatch")

    changed = copy.deepcopy(source)
    changed["nodes"][0]["material"]["body"]["action"] = "system/succeed"
    call(["plan", "workflow"], call(["plan", "compile"], changed), error="unsupported_workflow_node")
    with sqlite3.connect(db) as sql:
        assert sql.execute("SELECT run_id FROM flows_runs").fetchall() == [("matched",)]
        assert sql.execute("SELECT count(*) FROM flows_attempts").fetchone() == (1,)
    assert list(path.glob("*-portable-count-lines")) == []

print("Imported action attestation matched the schema and version before run admission and kept a single durable attempt.")
