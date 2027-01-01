"""Emit a dependency-free TypeScript oracle from the pinned Smithers source."""

from pathlib import Path
from subprocess import check_output
import sys

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
ROOT = "packages/smithers/flows/patterns/src/internal"
repo = Path(sys.argv[1])


def source(name):
    return check_output(
        ["git", "-C", repo, "show", f"{REV}:{ROOT}/{name}.ts"], text=True
    )


def block(text, start, end="\n}"):
    first = text.index(start)
    last = text.index(end, first)
    print(text[first:last + len(end)])


# Only copy pure functions, avoiding the optional @smthrs/* runtime and
# Effect imports. A missing or renamed boundary fails this script.
checks = source("CheckSuiteMake")
quarantine = source("QuarantineMake")
compose = source("Compose")
escalation = source("EscalationMake")
block(quarantine, "const data =")
block(quarantine, "const outcome =")
block(quarantine, "export const isSucceeded =", "\n")
block(quarantine, "export const isQuarantined =", "\n")
print("const Quarantine = { isSucceeded, isQuarantined }")
for name in ["passed", "classify", "rows", "verdict"]:
    block(checks, f"export const {name} =")
block(compose, "export const ownTrue =", "\n\n")
block(compose, "export const accepted =", "\n\n")
block(escalation, "export const defaultEscalate =")
print(r"""
function report(label: string, data: string[]) {
  const digest = new Bun.CryptoHasher("sha256").update(JSON.stringify(data)).digest("hex")
  console.log(label, data.length, digest)
}
const flags = [undefined, null, false, true, 0, "false"]
const errors = [undefined, null, false, true, 0, "", {}, [1]]
const trace: string[] = []
const record = (v: unknown) =>
  trace.push(JSON.stringify([passed(v), defaultEscalate(v), accepted(v), classify("x", v)]))
for (const v of [null, false, true, 0, "", "approved", [], {approved:true}, {accepted:true}, {accepted:1}]) record(v)
for (const passed of flags) for (const ok of flags) for (const failed of flags) for (const error of errors) {
  record({passed, ok, failed, error})
}
report("signals", trace)

const outcomes: string[] = []
for (const value of errors.slice(1)) {
  const values = {
    plain: value,
    valid: {_tag:"Succeeded", member:"m", value},
    bad: {_tag:"Quarantined", member:"m", error:value},
    extra: {_tag:"Quarantined", member:"m", error:value, extra:1},
    wrong: {_tag:"Quarantined", member:0, error:value},
    missing: {_tag:"Succeeded", member:"m"},
    ["__proto__"]: {_tag:"Succeeded", member:"m", value:{error:value}},
  }
  for (const tolerant of [false, true]) {
    const results = rows(values, [...Object.keys(values), "constructor"], tolerant)
    outcomes.push(JSON.stringify(results))
    for (const strategy of ["all-pass", "any-pass", "majority"]) {
      outcomes.push(JSON.stringify(verdict(results, strategy)))
    }
  }
}
report("outcomes", outcomes)
""")
