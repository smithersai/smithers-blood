"""Verify descriptor authority and diagnostics at the native command boundary."""

import json
from pathlib import Path
import subprocess
import sys


binary = Path(sys.argv[1]).resolve()


def project(capabilities, **values):
    result = subprocess.run([binary, "registry", "project-effects"],
                            input=json.dumps({"capabilities": capabilities, **values}).encode(), capture_output=True, timeout=10)
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


base = {"reads": [], "writes": [], "mode": "hermetic", "onConflict": "serialize", "tier": "sealed"}
assert project(["read", "model:call:smart", "JJ:DIFF:workspace"]) == {"effects": base, "problems": []}
assert project(["read", "shell"], delegateGrant=["read"]) == {"effects": base, "problems": []}
assert project(["FS:WRITE:subdir\\..\\output"]) == {"effects": {**base, "tier": "compensable"}, "problems": []}
for path in ("/root", "../root", "foo/../../root", "C:\\root", "c:root", "./~root", "git:root", "work/$HOME", "foo%%NAME%/out"):
    assert project([f"fs:write:{path}"])["effects"]["tier"] == "irreversible"
for path in ("foo/out", "foo/../out", "foo%literal", "foo%%/out", "foo/./out"):
    assert project([f"fs:write:{path}"])["effects"]["tier"] == "compensable"
effect = project(["fs:write:notes.md"], declaration={"tier": "sealed", "reads": ["in"], "writes": ["out"], "onConflict": "lane"})
assert effect == {"effects": {**base, "reads": ["in"], "writes": ["out"], "onConflict": "lane", "tier": "compensable"},
                  "problems": [{"_tag": "underClassifiedTier", "declared": "sealed", "projected": "compensable"}]}
assert project(["read"], declaration={"tier": "misspelled"}) == {
    "effects": {**base, "tier": "irreversible"}, "problems": [{"_tag": "invalidTier"}],
}
wide = {**base, "reads": ["**"], "writes": ["**"], "mode": "expected", "tier": "irreversible"}
assert project(["*"], declaration={"onConflict": "fail"}) == {"effects": {**wide, "onConflict": "fail"}, "problems": []}
assert project([], declaration=None) == {"effects": wide, "problems": [{"_tag": "unreadableDeclaration"}]}
assert project([], declaration={"reads": ["okay", 7], "writes": {}, "mode": "typo", "onConflict": True}) == {
    "effects": wide,
    "problems": [{"_tag": "unreadableMember", "member": "reads"}, {"_tag": "unreadableMember", "member": "writes"},
                 {"_tag": "invalidMode"}, {"_tag": "invalidOnConflict"}],
}

print("Registry effects preserved inferred tiers, conflict policy, and conservative admission of unreadable declarations.")
