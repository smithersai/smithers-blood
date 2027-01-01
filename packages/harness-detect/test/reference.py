"""Emit the pinned, dependency-free TypeScript implementation and inert scenarios.

The only runtime import outside the detector is the account length from the
RPC module. Extract it and the RPC id list from the same immutable revision.
"""
from pathlib import Path
import re
import subprocess
import sys


REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
DETECT = "packages/smithers/agent/harness-detect/src"


def source(path):
    return subprocess.check_output(
        ["git", "-C", sys.argv[1], "show", f"{REV}:{path}"], text=True
    )


rpc = source("packages/rpc/src/LocalApp.ts")
for pattern in [r"export const ACCOUNT_MAX_LENGTH = [0-9]+", r"export const HARNESS_IDS = \[[^\]]+\] as const"]:
    print(re.search(pattern, rpc).group(0))
for name in [
    "internal/PortablePath", "internal/Read", "DisplayText", "HarnessHost",
    "Detectors", "Probe", "Detect", "Select"
]:
    code = source(f"{DETECT}/{name}.ts")
    # Link the original declarations into one offline TypeScript module.
    code = re.sub(r'^import (?:type )?\{[^}]*\} from "[^"]+"\s*$', '', code, flags=re.M)
    assert not re.search(r"^import\b", code, re.M), name
    print(code)
print(Path(__file__).with_name("scenarios.ts").read_text())
