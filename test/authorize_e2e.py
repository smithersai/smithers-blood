"""Exercise capability claim decisions through the agent authorization CLI."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()


def rule(effect, action, resource):
    return {"effect": effect, "pattern": {"action": action, "resource": resource}}


def authorize(claims, rules, expected=None, *, name="fixture-tool", slot=None):
    if slot is None:
        slot = {"chain": "test-chain", "link": 0, "ordinal": 0}
    request = {"request": {"name": name, "capabilities": claims, "slot": slot}, "rules": rules}
    result = subprocess.run([binary, "permission", "authorize", "--json"], input=json.dumps(request).encode(),
                            capture_output=True, timeout=15)
    if expected is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == expected, (str(expected), result.stderr[:240])
    else:
        assert result.returncode == 0 and not result.stderr, result
        material = json.dumps(rules, ensure_ascii=False, separators=(",", ":")).encode()
        digest = hashlib.sha256(b"authorize-policy-v1:" + material).hexdigest()
        assert json.loads(result.stdout) == {"authorized": True, "name": name, "slot": slot,
                                            "capabilities": claims, "policyDigest": digest}, result


def ask(claim):
    return {"error": "approval_required", "claim": claim}


def deny(claim):
    return {"error": "denied", "claim": claim}


all_access = rule("allow", "*", "**")
summary = rule("allow", "fs:read", "src/**")
private_key = rule("deny", "fs:read", "src/private/key")
public_only = rule("allow", "fs:read", "src/public/**")
unrelated = rule("deny", "fs:read", "docs/private/**")
concrete = "fs:read:src/public/guide"
wild = "fs:read:src/**"

authorize([], [], ask("*"))
private_access = rule("allow", "net:private", "**")
authorize([], [all_access], ask("*"))
authorize([], [all_access, private_access])
authorize(["*:**"], [all_access], ask("*:**"))
authorize(["*:**"], [all_access, private_access])
authorize(["net:*"], [all_access], ask("net:*"))
authorize(["net:*"], [all_access, private_access])
authorize(["net:private"], [all_access], ask("net:private"))
authorize(["net:private"], [private_access, rule("deny", "net:*", "private/*")], deny("net:private"))
authorize([wild], [all_access, private_key], deny(wild))
authorize([wild], [all_access, private_key, public_only], deny(wild))
authorize([wild], [summary, private_key, summary])
authorize([wild], [public_only], ask(wild))
authorize([wild], [summary, unrelated])
authorize([concrete], [summary, private_key])
authorize([wild], [summary, private_key], deny(wild))
authorize(["wrong", wild], [summary, private_key], deny(wild))
authorize(["wrong", concrete], [summary], ask("wrong"))
authorize(["fs:read"], [summary], ask("fs:read"))
authorize(["fs:read"], [rule("allow", "fs:read", "**")])
authorize(["fs:read:./src/**"], [summary], ask("fs:read:./src/**"))
authorize(["fs:read:*/../x"], [all_access], deny("fs:read:*/../x"))
authorize(["fs:read:/src/../**"], [all_access], deny("fs:read:/src/../**"))
authorize(["fs:read:./src/**"], [all_access, private_key], deny("fs:read:./src/**"))
authorize(["fs:read:./src/**"], [all_access, unrelated])
authorize(["fs:read:src/**"], [all_access, rule("allow", "net:private", "**"), private_key], deny("fs:read:src/**"))
authorize(["net:private:host:4771"], [all_access], ask("net:private:host:4771"))
authorize(["net:private:host:4771"], [rule("allow", "net:private", "host:*")])
authorize(["proc:spawn:npm"], [rule("allow", "proc:*", "npm *")])
authorize(["fs:read:"], [rule("allow", "fs:read", "")])
authorize(["same"] * 129, [], {"error": "authorize_unavailable"})
authorize([wild], [rule("allow", "invalid:*", "**")], {"error": "authorize_unavailable"})
authorize([wild], [summary], {"error": "authorize_unavailable"}, name="")
authorize(["a" * (3 * 4096 + 33)], [], {"error": "authorize_unavailable"})

authorize([wild], [summary], {"error": "authorize_unavailable"}, slot={"chain": "", "link": 0, "ordinal": 0})
authorize([wild], [summary], {"error": "authorize_unavailable"},
          slot={"chain": "fixture", "link": 0, "ordinal": 9007199254740992})
large_exact = "net:get:" + "b" * 4096
expensive = rule("ask", "net:get", "*" + "a" * 4095)
cover = rule("allow", "net:get", "**")
authorize([large_exact], [expensive, cover])
authorize([large_exact] * 4, [expensive, cover], {"error": "authorize_unavailable"})

print("Agent authorization passed catalog claims, conflicting patterns, exact capabilities, and approval precedence.")
