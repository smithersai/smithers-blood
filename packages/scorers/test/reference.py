"""Emit a Bun parity oracle using the exact pinned Smithers scoring functions."""

from pathlib import Path
from subprocess import check_output
import re
import sys

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
REPO = Path(sys.argv[1])
ROOT = "packages/smithers/agent/scorers/src"
CANON = "packages/smithers/flows/canonical/src/internal"


def read(name, root=ROOT):
    return check_output(
        ["git", "-C", REPO, "show", f"{REV}:{root}/{name}.ts"], text=True
    )


def include(text):
    # The selected files use only one-line imports. A new import or an
    # upstream rename will fail the generated program instead of being mocked.
    print(re.sub(r"^export ", "", re.sub(r"^import .*$", "", text, flags=re.M), flags=re.M))


def module(name, source, exports):
    print(f"const {name} = (() => {{")
    include(source)
    print(f"return {{ {exports} }} }})()")


print('import * as Effect from "effect/Effect"')
print('import * as Schema from "effect/Schema"')
for name in ["describe", "slotFailure", "nativeBrand", "canonicalize"]:
    include(read(name, CANON))
print("""
const sha = (s: string) => new Bun.CryptoHasher("sha256").update(s).digest("hex")
const Digest = { canonical: canonicalize, digest: sha }
const report = (label, rows) => console.log(label, rows.length, sha(JSON.stringify(rows)))
""")
include(read("ScorerError"))
module("Json", read("internal/json"), "lossyPath")
module("Scorer", read("Scorer"), "make, validate")
module("Sampling", read("Sampling"), "decide")
module("Gate", read("ScoreGate"), "expectScores, combine, grade")
builtins = read("Scorers")
module("Builtins",
       builtins[:builtins.index("export interface SchemaAdherenceOptions")] +
       builtins[builtins.index("export interface DiffOptions"):],
       "exact, contains, latency, touchedFiles, diffSize")
jobs = read("Scoring")
include(jobs[jobs.index("export const jobIdentity ="):jobs.index("interface Failure")])
print(r"""
const call = (effect) => Effect.runPromise(effect)
const scores = [Builtins.exact(), Builtins.contains(), Builtins.latency({maxMs:10}),
  Builtins.latency({maxMs:10,warnMs:2}), Builtins.diffSize({max:3}), Builtins.touchedFiles({max:1}),
  Scorer.make({id:"judge",version:"π",config:{"ﬀ":false,"𐀀":1e-7,a:{b:1}},score:()=>Effect.succeed({score:1})})]
report("identity", scores.map(s => s.scorerKey))
console.log("job",jobIdentity(["","🧭","a:b","e\u0301"]))

const samples = []
for (const key of ["a","étape","x:y","🧭",""]) for (const id of ["c",":","𐀀"]) {
  for (const seed of ["s","a:b","π"]) for (let n=1;n<8;n++) {
    samples.push(await call(Sampling.decide({ratio:n/8,seed},key,id)))
  }
}
report("sampling", samples)

const gates = []
for (let i=0;i<=6;i++) for (let j=0;j<=6;j++) for (const threshold of [0,0.5,0.7,1]) {
  const values = [i,j].map((n,k) => ({
    case:k ? "blue" : "red", stepKey:"k", scorer:"s",
    ...(n===6 ? {kind:"inconclusive",reason:"offline"} : {kind:"score",value:n/5})
  }))
  const pending = Gate.expectScores(values)
  const results = await Promise.all([pending.mean(threshold),pending.min(threshold),
    pending.perCase({red:threshold,blue:threshold,absent:threshold})].map(call))
  for (const result of [...results,Gate.combine(results,["environment","offline"])]) {
    gates.push(Gate.grade(result))
  }
}
report("grade",gates)

const latency = []
for (const scorer of scores.slice(2,4)) for (let ms=0;ms<12;ms++) {
  latency.push(canonicalize(await call(scorer.score({input:null,output:null,context:{latencyMs:ms}}))))
}
report("latency",latency)

const diff = []
for (let old=0;old<4;old++) for (let next=0;next<4;next++) for (const shift of [-1,0,1]) {
  const output = "--- a/file\n+++ b/file\n@@ -1,"+old+" +1,"+next+" @@\n" +
    "-a\n".repeat(old) + "+b\n".repeat(Math.max(0,next + shift))
  for (const scorer of scores.slice(4,6)) {
    diff.push(await call(scorer.score({input:null,output}).pipe(
      Effect.map(result=>canonicalize(result)), Effect.catch(error=>Effect.succeed(error.code)))))
  }
}
report("diff",diff)
""")
