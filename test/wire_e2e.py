"""Check the installed Blood wire contract against independent Smithers schema digests."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

cli = Path(sys.argv[1]).resolve(strict=True)


def invoke(*args, data=b"", code=0):
    p = subprocess.run([cli, "factory", *args], input=data, capture_output=True, timeout=20)
    assert p.returncode == code, (args, p.returncode, p.stderr[:300], p.stdout[:300])
    if code == 2:
        assert p.stderr and not p.stdout
        return
    assert not p.stderr, (args, p.stderr)
    return json.loads(p.stdout)


def digest(value):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# Smithers ab9230be, generated independently from api/Schema.ts tools(SCOPES), body() and
# metadata. Compare parsed schemas so member order is immaterial.
catalog = invoke("schema")
assert len(catalog["tools"]) == len(catalog["methods"]) == 20
assert len(catalog["eventTypes"]) == 22
assert len(catalog["fixedResources"]) + len(catalog["resourceTemplates"]) == 10
assert digest(catalog) == "c29e1304b481ca75f5e605d9702da6297b2eed5b2d868768a8578659b2e3ce59"
bodies = {key: invoke("schema", "body", key) for key in catalog["definitions"]}
assert digest(bodies) == "c2e503fd1b3602eb00afa2e81f1e5f4be51d2105619b9935e4b1a5744fc0db5a"
for name, tool in zip(catalog["methods"], catalog["tools"], strict=True):
    assert tool["name"] == "ci_" + name
    for side in ("input", "output"):
        assert invoke("schema", side, name) == tool[side + "Schema"]

assert invoke("validate", "input", "queue", data=b"{}") == []
assert invoke("validate", "input", "queue", data=b'{"limit":101}', code=1) == [
    {"path": "/limit", "message": "is too large"}
]
assert invoke("validate", "input", "queue", data=b'{"limit":1,"li\\u006dit":1}', code=1) == [
    {"path": "/limit", "message": "is repeated"}
]
invoke("validate", "input", "hint", data=b'{"key":"k","rev":0,"text":null}')
hint = "🩸" * 2000
for text, code in ((hint, 0), (hint + "a", 1)):
    wire = json.dumps({"key": "k", "rev": 0, "text": text}, ensure_ascii=False).encode()
    issues = invoke("validate", "input", "hint", data=wire, code=code)
    assert hint not in str(issues)
for data in (b'{"key":"k","rev":0,"text":"\\ud800"}', b"{}{}", b"null", b"{", b""):
    invoke("validate", "input", "hint", data=data, code=1)
invoke("validate", "input", "settings", data=b"\xff", code=2)
invoke("validate", "input", "status", data=b" " * (8 * 1024 * 1024 + 1), code=1)
invoke("validate", "body", "Counts", data=b'{"required":1,"passedFresh":0,"reused":0,"failed":0,"incomplete":0}', code=1)
invoke("schema", "body", "__proto__", code=2)
invoke("schema", "input", "unknown", code=2)
invoke("validate", "input", code=2)
print("Factory catalog, 65 standalone schemas, exact diagnostics, UTF-8, size and closed input checks passed.")
