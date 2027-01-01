"""Link reviewed, pinned upstream modules into one offline TypeScript oracle.

The executable file is emitted to stdout. No checkout, package resolution,
provider adapters or tests from the source tree are executed by this script.
"""
import argparse
from pathlib import Path
import re
import subprocess

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
TESTING = "packages/testing/src"
CANONICAL = "packages/smithers/flows/canonical/src"

parser = argparse.ArgumentParser()
parser.add_argument("checkout")
parser.add_argument("--effect", default="effect", help="already-installed Effect 4.1.1 import path")
args = parser.parse_args()
if not re.fullmatch(r"[a-zA-Z0-9./_@-]+", args.effect):
    parser.error("Invalid effect import")


def source(name, root=TESTING):
    text = subprocess.check_output(
        ["git", "-C", args.checkout, "show", f"{REV}:{root}/{name}.ts"], text=True
    )
    # Imports are linked explicitly below. Type annotations are erased by Bun.
    text = re.sub(r'^import (?:type )?(?:\* as \w+|\{[^}]*\}) from "[^"]+"\s*$', '', text, flags=re.M)
    text = re.sub(r"^export ", "", text, flags=re.M)
    text = re.sub(r"/\*\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"^ *//.*$", "", text, flags=re.M)
    assert not re.search(r"^(import|export)\b", text, re.M)
    return text


def link(name, body, exports):
    print(f"const {name} = (() => {{\n{body}\nreturn {{ {exports} }}\n}})()")


print('import { Cause, Context, Deferred, Effect, Exit, Fiber, Layer, Option, Ref, Schema, Stream }'
      f' from "{args.effect}"')
print('import { createHash } from "node:crypto"')

errors = source("TestingError")
# The combined Code schema imports the scorer and flow runtime. The assertion
# classes use their own literal schemas and do not require that combined union.
print(errors[errors.index("const constantCode"):errors.index("const Code =")])
print(errors[errors.index("class PlanAssertionError"):errors.index("class CapabilityContractError")])
print(errors[errors.index("class EngineUnavailableError"):errors.index("class ExecutionConflictError")].strip())
print(errors[errors.index("class ExecutionConflictError"):].split("}) {}", 1)[0] + "}) {}")
print(source("Record", CANONICAL))
for part in ["slotFailure", "describe", "nativeBrand", "canonicalize"]:
    print(source(f"internal/{part}", CANONICAL))
print(source("internal/Structural"))
# Graph readers receive already-built graph data. Only the digest primitive
# is supplied by the host. The material and RFC 8785 serializer are upstream.
print("""
const Digest = {canonical:canonicalize, digest: text => createHash("sha256").update(text).digest("hex")}
const Graph = {drafts:g => g.nodes.map(n => n.draft), nodes:g => g.nodes, edges:g => g.edges}
""")
link("Plan", source("Plan"), "make, keys, fromGraph, render, node, edge")
link("Plans", source("PlanAssertions"), "expectPlan, expectPlans, expectKeyGoldens")
link("Journals", source("JournalAssertions"), "expectJournal")
link("Divergence", source("Divergence"), "firstDivergence, assertNoDivergence")
link("Fixtures", source("Fixture"), "decode, canonicalRequestDigest, recordedRequest, index")
print("const {canonicalRequestDigest} = Fixtures")
link("Models", source("ModelLike"), "ModelLike, modelErrorTag")
print("const {ModelLike, modelErrorTag} = Models")
link("Recorded", source("RecordedModel"), "make")
link("Subjects", source("EngineSubject"), "EngineSubject")
print("const EngineSubjectTag = Subjects.EngineSubject")
print(source("internal/Execution"))
print(source("internal/MemoryEngineOwner"))
link("Memory", source("MemoryEngine"), "make, makeStore")
link("Pin", source("internal/Pin").split("const WaitBudget =", 1)[0], "assert, invoke")
print("const {assert, invoke} = Pin")
link("Identity", source("pins/Identity"), "cases")
link("Resume", source("pins/Replay"), "cases")
print(Path(__file__).with_name("scenarios.ts").read_text())
