"""Compare native canonical JSON, allocation scopes, and durable keys to independent oracles."""

from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()
seed = 70477


def command(verb, source, error=None):
    result = subprocess.run([binary, "keys", verb], input=source.encode(), capture_output=True, timeout=20)
    if error:
        assert result.returncode == 1 and not result.stdout and result.stderr.decode().strip() == error, result
        return None
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def canonical(value):
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(compact(key) + ":" + canonical(value[key])
                              for key in sorted(value, key=lambda name: name.encode("utf-16-be"))) + "}"
    return compact(value)


def key(document):
    return "key1_" + sha256(document.encode()).hexdigest()


def units(text):
    return len(text.encode("utf-16-le")) // 2


raw = r'{"2":1,"10":2,"\u0000":"\u0001\n/🚀","\ud800\udc00":4,"ﬀ":true,"dup":[{"z":0,"z":4}]}'
expected = canonical(json.loads(raw))
assert command("canonical", raw) == {"canonical": expected}
assert command("derive", raw) == {"key": key(expected)}
assert command("canonical", "[1e20,1e21,1e-6,1e-7,-0.00]") == {
    "canonical": "[100000000000000000000,1e+21,0.000001,1e-7,0]",
}
command("canonical", r'{"\ud800":17}', "canonical_lone_surrogate")
command("derive", "[1e999]", "canonicalization_failed")
command("canonical", "[1e999]", "canonical_non_finite")
command("canonical", "{", "canonical_malformed")
command("canonical", '"' + "x" * (2 * 1024 * 1024) + '"', "canonical_resource_limit")
command("canonical", "[" + ",".join(["0"] * 100000) + "]", "canonical_resource_limit")
command("scope", compact({"kind": "other", "name": "x"}), "invalid_allocation_identity")
command("scope", compact({"kind": "action", "name": "x", "idempotency": None}), "invalid_allocation_identity")
command("scope", compact({"kind": "action", "name": "x", "site": None}), "invalid_allocation_identity")
for invalid in ({"ordinal": 9007199254740992}, {"ordinal": -1}, {"ordinal": 1.25},
                {"parentScope": ""}, {"parentScope": None}, {"runId": ""}, {"tier": "sealed"}):
    command("invocation", compact({"runId": "r", "ordinal": 1, "tier": "unsealed", **invalid}), "invalid_invocation")
assert command("invocation", '{"runId":"r","ordinal":1e0,"tier":"unsealed"}') == command(
    "invocation", '{"runId":"r","ordinal":1,"tier":"unsealed"}',
)

rng = Random(seed)
parts = ["\\", "𐀀", "ﬀ", "/g:", "雪", "\n", "\x00", ":", "🧪", "k", "0"]
for index in range(72):
    names = rng.sample(parts, rng.randrange(2, len(parts) + 1))
    value = {name: {"2": [rng.randrange(-999, 1000), name], "10": None} for name in names}
    raw = compact(value)
    encoded = canonical(value)
    assert command("canonical", raw) == {"canonical": encoded}, (seed, index)
    assert command("derive", raw) == {"key": key(encoded)}, (seed, index)
    name = "".join(rng.sample(parts, rng.randrange(1, 5)))
    scope = f"action/{units(name)}:{name}"
    allocation = {"kind": "action", "name": name}
    if index % 3 == 0:
        allocation["idempotency"] = raw
        scope += "/s:" + sha256(raw.encode()).hexdigest()
    elif index % 3 == 1:
        allocation["idempotency"] = value
        scope += "/c:" + key(canonical({"kind": "declaration", "input": value}))
    if index % 4:
        allocation["site"] = site = rng.choice(parts)
        scope += f"/g:{units(site)}:{site}"
    assert command("scope", compact(allocation)) == {"scope": scope}, (seed, index)
    invocation = {"runId": "run-🚀", "ordinal": index, "tier": "compensable"}
    if index % 2:
        invocation["parentScope"] = scope
    want = key(canonical({"kind": "invocation", **invocation}))
    assert command("invocation", compact(invocation)) == {"key": want}, (seed, index)

print(f"Canonical JSON and durable keys passed 72 generated identity documents (seed {seed}).")
