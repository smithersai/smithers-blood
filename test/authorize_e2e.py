"""Exercise capability claim decisions through the agent authorization CLI."""

import json
from pathlib import Path
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()


def rule(effect, action, resource):
    return {"effect": effect, "pattern": {"action": action, "resource": resource}}


def authorize(claims, rules, expected=None, *, name="fixture-tool"):
    request = {"request": {"name": name, "capabilities": claims}, "rules": rules}
    result = subprocess.run([binary, "permission", "authorize", "--json"], input=json.dumps(request).encode(),
                            capture_output=True, timeout=15)
    if expected is not None:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == expected, (request, result)
    else:
        assert result.returncode == 0 and not result.stderr, result
        assert json.loads(result.stdout) == {"authorized": True}, result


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
authorize([], [all_access])
authorize(["*:**"], [all_access])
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
authorize(["fs:read:*/../x"], [all_access], ask("fs:read:*/../x"))
authorize(["net:private:host:4771"], [all_access], ask("net:private:host:4771"))
authorize(["net:private:host:4771"], [rule("allow", "net:private", "host:*")])
authorize(["proc:spawn:npm"], [rule("allow", "proc:*", "npm *")])
authorize(["fs:read:"], [rule("allow", "fs:read", "")])
authorize(["same"] * 129, [], {"error": "authorize_unavailable"})
authorize([wild], [rule("allow", "invalid:*", "**")], {"error": "authorize_unavailable"})
authorize([wild], [summary], {"error": "authorize_unavailable"}, name="")

print("Agent authorization passed catalog claims, conflicting patterns, exact capabilities, and approval precedence.")
