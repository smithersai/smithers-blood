"""Check native Agent Skills parsing, failsafe YAML, and typed refusals."""

import json
from pathlib import Path
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()


def read(source, error=None):
    result = subprocess.run([binary, "registry", "parse-skill"], input=source.encode(), capture_output=True, timeout=10)
    if error:
        assert result.returncode == 1 and not result.stdout, result
        refusal = json.loads(result.stderr)
        assert refusal["_tag"] == "flows/core/MarkdownError" and refusal["code"] == error, refusal
        assert "synthetic-redaction-marker" not in refusal["message"]
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def skill(fields, body="# Markdown\n"):
    return f"---\n{fields}\n---\n{body}"


frontmatter = ["name: valid-skill", "description: >-", "  a folded", "  description", "allowed-tools: 'alpha  beta\t雪'",
               "license: 123", "compatibility: untyped", "metadata: { enabled: true, empty: , limit: 42 }",
               "extra: &shared [false, 012, ~, { nested: '雪' }]", "reused: *shared"]
parsed = read(skill("\n".join(frontmatter), "\n# Body\n --- \nfinal"))
assert parsed == {"name": "valid-skill", "description": "a folded description", "allowedTools": ["alpha", "beta", "雪"],
                  "extra": {"license": "123", "compatibility": "untyped", "metadata": {"enabled": "true", "empty": "", "limit": "42"},
                            "extra": ["false", "012", "~", {"nested": "雪"}],
                            "reused": ["false", "012", "~", {"nested": "雪"}]},
                  "body": "\n# Body\n --- \nfinal"}
assert len(read(skill("name: emoji\ndescription: " + "😀" * 1024))["description"]) == 1024

read("description: synthetic-redaction-marker", "skill_missing_frontmatter")
for fields, error in [
    ("{}\n", "skill_missing_name"),
    ("- one\n- two", "skill_invalid_frontmatter"),
    ("name:\ndescription: x", "skill_missing_name"),
    ("name: invalid--name\ndescription: x", "skill_invalid_name"),
    ("name: " + "a" * 65 + "\ndescription: x", "skill_invalid_name"),
    ("name: good\ndescription:", "skill_missing_description"),
    ("name: good\ndescription: " + "😀" * 1025, "skill_invalid_description"),
    ("name: good\ndescription: x\nallowed-tools: [a, b]", "skill_invalid_allowed_tools"),
    ("name: good\ndescription: x\nlicense: {nested: a}", "skill_invalid_license"),
    ("name: good\ndescription: x\ncompatibility: ''", "skill_invalid_compatibility"),
    ("name: good\ndescription: x\nmetadata: {field: [a]}", "skill_invalid_metadata"),
    ("name: good\ndescription: x\nmetadata: {__proto__: synthetic-redaction-marker}", "skill_invalid_frontmatter"),
    ("name: good\ndescription: x\nrecursive: &cyc [*cyc]", "skill_invalid_frontmatter"),
    ("name: good\ndescription: x\nname: repeated", "skill_invalid_frontmatter"),
    ("name: good\ndescription: x\nunknown: { ? [a, b] : synthetic-redaction-marker }", "skill_invalid_frontmatter"),
]:
    read(skill(fields), error)

print("Agent Skills parsing preserved failsafe values, exact prompt text, and intrinsic YAML and field rules.")
