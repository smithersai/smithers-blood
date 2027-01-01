"""Emit a Bun TypeScript oracle from reviewed, checksum-pinned pure functions.

    python3 stage7_reference.py /path/to/flat/stage7 > oracle.ts
    bun --no-install --no-env-file oracle.ts

No project imports, package loading, execution, signing or host setup.
Compare the printed vectors to build_{attempt,ledger,environment}_tests.blood.
"""

from hashlib import sha256
from pathlib import Path
import sys


CHECKSUMS = {
    "Build": "d83c0f32a32785e448d79f285d2f1a2916a0f6e29e91b440e0f72f4805635004",
    "ExecutionEvidence": "a78b5d7af981211824ea0c6a66c9d5371448d0e7cd65352fbfaf5e3d1df45dbe",
    "ExecutionTap": "3e3c985e4b45e82a728637d09d2a17a0e41c6b9f422cc78078043cff43f9752e",
    "EvidenceLedger": "46c5ddb6b27c952de2936d399e8f4ed6d6286d2b2a281de3b5677f0910173f62",
    "Proof": "44b8dbc58feeb794aba84086b4a123cd05467d1c515618e87f6b5e8346125771",
}


def section(name, start, end):
    data = (Path(sys.argv[1]) / f"{name}.ts").read_bytes()
    if sha256(data).hexdigest() != CHECKSUMS[name]:
        raise SystemExit(f"unreviewed snapshot for {name}")
    return "\n".join(data.decode().splitlines()[start - 1 : end])


print("""
import {createHash} from 'node:crypto'
import * as Path from 'node:path'
const byCodeUnit = (a, b) => a < b ? -1 : a > b ? 1 : 0
const compareText = byCodeUnit
// Plain JSON only. The witness wrappers require a separate engine and store.
const witnessOf = (output) => {
  if (typeof output !== "string") throw Error("fixture needs a real witness decoder")
}
""")
print(section("ExecutionTap", 118, 133))
print("""
const canonicalDigest = digestOf
const failureFingerprint = units => digestOf(["red", ...[...new Set(units)].sort(compareText)])
""")
print(section("ExecutionEvidence", 72, 88))
print(section("ExecutionEvidence", 149, 166))
print(section("ExecutionEvidence", 288, 301))
print(section("ExecutionEvidence", 399, 440))
print("const ExecutionEvidence = {statusOf, outcomeOf}")
print(section("ExecutionTap", 160, 228))
print(section("EvidenceLedger", 26, 91))
print(section("EvidenceLedger", 131, 213).replace("const make =", "const ledger ="))
print(section("Build", 203, 227))
print(section("Build", 292, 292))
print(section("Build", 316, 316))
print(section("Proof", 90, 90))
print(section("Proof", 110, 119))
print(section("Proof", 152, 155))
print(section("Build", 412, 509))
print(Path(__file__).with_name("stage7_vectors.ts").read_text())
