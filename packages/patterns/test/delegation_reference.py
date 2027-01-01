"""Extract pure checks from the pinned Smithers delegation and Trellis sources."""

from pathlib import Path
from subprocess import check_output
import sys


REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
ROOT = "packages/smithers/flows/patterns/src"
repo = Path(sys.argv[1])


def source(name):
    return check_output(
        ["git", "-C", repo, "show", f"{REV}:{ROOT}/{name}.ts"], text=True
    )


def block(text, start, end="\n}"):
    first = text.index(start)
    last = text.index(end, first)
    print(text[first:last + len(end)])


# These constructors project the exact code/path/message records the declared
# failure exposes. All checks and paths below are the actual pinned functions.
print("""
class TrellisError { constructor(x) { Object.assign(this, x) } }
class DelegationError { constructor(x) { Object.assign(this, x) } }
""")
trellis = source("internal/TrellisMake")
block(trellis, "export const container =", "\n\n")
block(trellis, "export const childPath =", "\n\n")
block(trellis, "export const leaves =")
block(trellis, "const bounded =", "\n")
block(trellis, "export const admissionRefusal =", "\n}\n")
block(trellis, "const shape =")
block(trellis, "const validatePlan =")
block(trellis, "export const validate =", "\n\n")
delegation = source("DelegationChain")
block(delegation, "const positive =", "\n")
block(delegation, "const refuse =", "\n\n")
block(delegation, "const checkBounds =")
block(delegation, "export const bound =", "\n\n")
print(r"""
function report(label, rows) {
  const sha = new Bun.CryptoHasher("sha256").update(JSON.stringify(rows)).digest("hex")
  console.log(label, rows.length, sha)
}
const a = {agent:{goal:"ok"}}
const seeds = [
  null, true, "agent", [], {}, {other:1}, {...a,parallel:[]},
  {agent:null}, {agent:[]}, {agent:{goal:"",seat:1}}, {agent:{goal:"ok",seat:null}},
  {agent:{goal:"  ",seat:""}}, {agent:{goal:"π🚀",seat:"review",extra:false}},
  {parallel:1}, {sequence:[]}, {parallel:[]}, a,
  {sequence:[a,a]}, {parallel:[a,a,a]}, {parallel:[a,{},false]},
]
const rows = []
for (const seed of seeds) {
  const forms = [
    seed, {parallel:[seed,a]}, {sequence:[a,seed]}, {parallel:[a,a,a,seed]},
    {sequence:[{parallel:[a,a]},{parallel:[a,seed]}]},
    {sequence:[{parallel:[{sequence:[seed]}]}]},
  ]
  for (const plan of forms) for (let n=1; n<=4; n++) {
    const errors = validate(plan, {depth:n, fuel:n, fanout:n})
    rows.push(JSON.stringify(errors.length ? errors : leaves(plan)))
  }
}
report("admission", rows)

const limits = []
for (const tierOrder of [[], ["weak"], ["weak","strong"], ["a","weak","b","a"]]) {
  for (const maxDepth of [0,1,3,9007199254740992]) for (const maxDeriskRounds of [0,1,2]) {
    for (const concurrency of [undefined,0,2,9007199254740992]) {
      const options = {tierOrder,maxDepth,maxDeriskRounds,concurrency}
      const refusal = checkBounds(options, ["weak","strong"])
      limits.push(refusal ? JSON.stringify(refusal) : String(bound(options)))
    }
  }
}
report("bounds", limits)
""")
