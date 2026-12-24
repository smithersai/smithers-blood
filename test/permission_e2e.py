"""Exercise the native permission CLI and its denial and validation boundaries."""

import json
from pathlib import Path
import subprocess
import sys

binary = Path(sys.argv[1]).resolve()


def rule(effect, action, resource):
    return {"effect": effect, "pattern": {"action": action, "resource": resource}}


def evaluate(action, resource, sets, expected, *, error=False):
    request = {"capability": {"action": action, "resource": resource}, "rulesets": sets}
    result = subprocess.run([binary, "permission", "evaluate", "--json"], input=json.dumps(request).encode(),
                            capture_output=True, timeout=15)
    if error:
        assert result.returncode == 1 and not result.stdout, result
        assert json.loads(result.stderr) == {"error": expected}
    else:
        assert result.returncode == 0 and not result.stderr, result
        assert json.loads(result.stdout) == {"effect": expected}, (request, result)


broad = rule("allow", "*", "**")
read = rule("allow", "fs:*", "**")
secret = rule("deny", "fs:read", "secrets/key")

evaluate("fs:read", "secrets/key", [], "ask")
evaluate("fs:read", "secrets/key", [[read, secret], [broad]], "deny")
evaluate("fs:read", "secrets/key", [[secret, broad], [rule("ask", "fs:read", "**")]], "ask")
evaluate("fs:read", "secrets/key", [[secret, broad], []], "allow")
evaluate("fs:read", "secrets//key", [[read, secret]], "deny")
evaluate("fs:read", "secrets/key/", [[read, secret]], "deny")
evaluate("fs:read", "./src/./out", [[read]], "allow")
evaluate("fs:read", "./src/./out", [[rule("allow", "fs:read", "src/**")]], "ask")
evaluate("fs:read", "./src/./out", [[read, rule("ask", "fs:read", "src/**")]], "ask")
for resource in ("/x/../key", "/x//key", "/x/key/", "../key", "*/../key", "~/./key", "a:\\.\\dir/../"):
    evaluate("fs:read", resource, [[read]], "deny")
evaluate("fs:read", "/", [[read]], "allow")
evaluate("net:private", "host:9843", [[broad]], "ask")
evaluate("net:private", "host:9843", [[rule("allow", "net:*", "**")]], "ask")
evaluate("net:private", "host:9843", [[broad, rule("allow", "net:private", "host:*")]], "allow")
evaluate("net:private", "host:9843", [[rule("deny", "net:*", "**")]], "deny")
evaluate("proc:spawn", "npm", [[rule("allow", "proc:spawn", "npm *")]], "allow")
evaluate("proc:spawn", "npm x", [[rule("allow", "proc:spawn", "npm *")]], "allow")
evaluate("proc:spawn", "npmx", [[rule("allow", "proc:spawn", "npm *")]], "ask")
evaluate("net:get", "🚀", [[rule("allow", "net:get", "?")]], "ask")
evaluate("net:get", "🚀", [[rule("allow", "net:get", "??")]], "allow")
evaluate("net:get", "🚀\n/π", [[rule("allow", "net:get", "??*?")]], "allow")
evaluate("net:get", "🚀" * 2048, [[broad]], "allow")
evaluate("net:get", "🚀" * 2049, [[broad]], "invalid_resource", error=True)
evaluate("net:get", "x", [[rule("allow", "*", "π" * 4097)]], "invalid_resource", error=True)
evaluate("net:*", "host", [[broad]], "invalid_capability_action", error=True)
evaluate("net:get", "host", [[rule("deny", "unknown:*", "**")]], "invalid_capability_action", error=True)
evaluate("net:get", "host", [[rule("permit", "*", "**")]], "invalid_json", error=True)
evaluate("net:get", "x", [[] for _ in range(65)], "policy_limit", error=True)
evaluate("net:get", "x", [[broad] * 1025], "policy_limit", error=True)
expensive = rule("deny", "*", "*" + "a" * 4095)
evaluate("net:get", "b" * 4096, [[expensive, broad]], "allow")
evaluate("net:get", "b" * 4096, [[expensive] * 5 + [broad]], "deny")

print("Permission CLI passed ordered rules, configured veto, UTF-16 glob, path refusals, and resource limits.")
