"""Exercise the native HumanTask answer validator over its JSON transport."""

import json
from pathlib import Path
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()


def invoke(verb, value=None, *, text=None):
    data = text if text is not None else json.dumps(value, ensure_ascii=False)
    return subprocess.run([binary, "human-task", verb, "--json"],
                          input=data.encode(), capture_output=True, timeout=20)


def answer(kind, value, expected=None, **question):
    result = invoke("validate", {"request": {"kind": kind, **question}, "value": value})
    reply = {"accepted": True} if expected is None else {"accepted": False, "complaint": expected}
    assert result.returncode == 0 and not result.stderr and json.loads(result.stdout) == reply, (reply, result)


answer("confirm", False)
answer("confirm", 0, "The answer must be a boolean.")
answer("ask", False, "The answer must be a string.")
answer("ask", "\u0000" * 21845)
answer("ask", "\u0000" * 21846, "The answer must fit within 131072 encoded bytes of well-formed text.")
answer("ask", "🐙" * 32767 + "ok")
answer("ask", "🐙" * 32767 + "end", "The answer must fit within 131072 encoded bytes of well-formed text.")
answer("select", "stable", options=["canary", "stable"])
answer("select", "stable", "The question declares no options to choose from.")
answer("select", "stable", "The question's options exceed the 256-member or 4096-byte limits.", options=["x" * 4095])
answer("rank", ["stable", "canary"], options=["canary", "stable"])
answer("rank", ["stable", "stable"], 'The ranking lists "stable" more than once.', options=["canary", "stable"])
answer("rank", ["stable"], "The ranking must list each of the 2 options exactly once, and it lists 1.", options=["canary", "stable"])
answer("rank", ["stable", None], "The ranking entry null is not one of canary, stable.", options=["canary", "stable"])
answer("rank", [], 'The question lists the option "stable" more than once, so no ranking can place it.', options=["stable", "stable"])
answer("json", {"required": [{"id": 42}]}, schema={"required": ["required"], "properties": {
    "required": {"items": {"required": ["id"], "properties": {"id": {"type": "integer"}}}}}})
answer("json", {"required": [{"id": 4.5}]}, '"required.0.id" must be an integer.', schema={"properties": {
    "required": {"items": {"properties": {"id": {"type": "integer"}}}}}})
answer("json", {}, 'the answer is missing the required property "toString".', schema={"required": ["toString"]})
answer("json", {"__proto__": 4}, schema={"required": ["__proto__"]})
answer("json", {"b": None, "a": [2]}, schema={"enum": [{"a": [2.0], "b": None}]})
answer("json", None, schema={"type": "object", "nullable": True})
answer("json", None, 'the answer must be one of {"a":2}.', schema={"type": "object", "nullable": True, "enum": [{"a": 2}]})
answer("json", "a string makes object keywords irrelevant", schema={"required": ["field"]})
answer("json", ["x"] * 10001, "the value exceeds the JSON members limit.")
answer("json", ["x"] * 10000, '"9999" makes the value too large to check: it contains more than 10000 JSON values.')
answer("json", {str(i): False for i in range(10001)},
       "the value makes the value too large to check: it contains more than 10000 JSON values.")
answer("json", {"key": "a" * 131071}, '"key" is not well-formed text within 131072 encoded bytes.')
answer("json", {"x" * 4095: 1}, '\"' + "x" * 64 + '\" contains an unbounded or ill-formed object key.')
answer("json", ["a" * 131070] * 2, '"1" exceeds the JSON byte limit.')
answer("json", None, '"items" uses the unsupported JSON Schema keyword "$ref".', schema={"items": {"$ref": "missing"}})

for value, expected in [
    ({"title": 7}, '"title" is not a string.'),
    ({"required": ["field", "field"]}, '"required" contains a duplicate property name.'),
    ({"required": [7]}, '"required.0" is not a string.'),
    ({"nullable": "yes"}, '"nullable" is not a boolean.'),
    ({"enum": []}, 'the answer declares an empty "enum".'),
    ({"properties": []}, 'the answer declares "properties" that is not an object.'),
    ({"properties": {str(index): {} for index in range(512)}}, '"511" exceeds the maximum JSON Schema node count of 512.'),
]:
    result = invoke("validate-schema", value)
    assert result.returncode == 0 and not result.stderr, result
    assert json.loads(result.stdout) == {"accepted": False, "complaint": expected}, result

schema = {"type": "boolean"}
for _ in range(32):
    schema = {"items": schema}
assert json.loads(invoke("validate-schema", schema).stdout) == {"accepted": True}
assert "maximum JSON Schema depth of 32" in json.loads(invoke("validate-schema", {"items": schema}).stdout)["complaint"]
value = 1
for _ in range(64):
    value = [value]
answer("json", value)
expected = '"' + ".".join(["0"] * 65) + '" exceeds the maximum JSON depth of 64.'
answer("json", [value], expected)

for raw, error in [('{"request":{"kind":"confirm"}}', "invalid_request"),
                   ('{"request":{"kind":"ask"},"value":"\\ud800"}', "invalid_json"),
                   ('{"request":{"kind":"json"},"value":{', "invalid_json"),
                   (" " * (4 * 1024 * 1024 + 1), "input_limit"),
                   ('{"request":{"kind":"json"},"value":[' + "0," * 100000 + "0]}", "input_limit")]:
    result = invoke("validate", text=raw)
    assert result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == error, result

print("HumanTask answer kinds, schema admission, own properties, byte budgets and JSON transport passed.")
