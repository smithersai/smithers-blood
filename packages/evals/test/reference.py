"""Emit a Bun oracle from the exact Smithers revision. No packages downloaded."""

from pathlib import Path
import re
from subprocess import check_output
import sys

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
REPO = Path(sys.argv[1])
EVALS = "packages/smithers/agent/evals/src"
SCORERS = "packages/smithers/agent/scorers/src"
CANON = "packages/smithers/flows/canonical/src/internal"


def read(name, root=EVALS):
    source = check_output(
        ["git", "-C", REPO, "show", f"{REV}:{root}/{name}.ts"], text=True
    )
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    source = re.sub(r"^import .*? from \"[^\"]+\"$", "", source, flags=re.M | re.S)
    # Disambiguate TypeScript generics in Bun's default TSX eval mode.
    source = source.replace("= <A>(", "= <A,>(")
    return re.sub("^export ", "", source, flags=re.M)


def module(name, source, exports):
    print(f"const {name} = (() => {{\n{source}\nreturn {{ {exports} }} }})()")


for lib in ["Cause", "Context", "Duration", "Effect", "Layer", "Option", "Schema"]:
    print(f'import * as {lib} from "effect/{lib}"')
for name in ["describe", "slotFailure", "nativeBrand", "canonicalize"]:
    print(read(name, CANON))
print("""
const sha = (s: string) => new Bun.CryptoHasher("sha256").update(s).digest("hex")
const Digest = { canonical: canonicalize, digest: sha }
const fingerprint = (label, rows) => console.log(label, rows.length, sha(JSON.stringify(rows)))
const call = effect => Effect.runPromise(effect)
""")
print(read("ScorerError", SCORERS))
module("Json", read("internal/json", SCORERS), "lossyPath")
module("Scorer", read("Scorer", SCORERS), "make, validate")
module("Sampling", read("Sampling", SCORERS), "decide")
module("Builtins", read("Scorers", SCORERS).split("const contains =")[0], "exact")
module("ScoreGate", read("ScoreGate", SCORERS), "combine, grade, expectScores")
print("const {combine, grade, expectScores} = ScoreGate")
for name in ["controlCharacters", "tupleKey", "CanonicalJson", "scorerLabel"]:
    print(read("internal/" + name))
print(read("EvalError"))
module("Suite", read("Suite"), "make, fromJsonLines")
module("Cases", read("CaseExecutor"), "CaseExecutor, make")
print("const {CaseExecutor} = Cases")
module("Trials", read("Trials"), "summarize, aggregate")
module("RunnerModule", read("Runner"), "Runner, run")
for dependency in ["Optimize", "EstimateBacktest"]:
    imports = "const CaseExecutor = Cases, Runner = RunnerModule\n"
    module(dependency, imports + read(dependency), "run")
module("Baseline", read("Baseline"), "write, load, fromRun")
module("Regression", read("Regression"), "compare")
module("Gate", read("Gate"), "check, ciGrade")
module("Report", read("Report"), "json, markdown")

print(r"""
const at = "2026-01-01T00:00:00.000Z"
const target = {name:"target"}
const exact = Builtins.exact()
console.log("exact",exact.scorerKey)
const suite = await call(Suite.fromJsonLines(
  '{"name":"π","input":"default"}\n{"name":"x:y","input":"different"}',
  {name:"fixed", concurrency:3, bindings:[{appliesTo:target, scorer:exact, sampling:"all", groundTruth:"default"}]}
))
const ids = []
const batch = {runBatchCorrelated: jobs => Effect.gen(function*() {
  const replies = []
  for (const job of jobs) {
    ids.push(job.identity)
    const measured = yield* job.score
    replies.push({identity:job.identity, observation:{...job.observation, ...measured, kind:"score", at:job.at}})
  }
  return replies.reverse()
})}
const run = await call(RunnerModule.run(suite, {scorer:batch, runId:"r", trials:3, k:2, at}).pipe(
  Effect.provideService(CaseExecutor, Cases.make(item => Effect.succeed({output:item.input,stepKey:"shared",latencyMs:3,target})))
))
const saved = Baseline.write(await call(Baseline.fromRun(run)))
const compared = await call(Regression.compare(await call(Baseline.load(saved)),run))
fingerprint("jobs",ids)
fingerprint("run",[saved, Report.json(compared), Report.markdown(compared),
  Gate.ciGrade(await call(Gate.check(compared,{min:1}))).summary])
const summaries = []
for (let n=1;n<=10;n++) for(let p=0;p<=n;p++) for(let k=1;k<=n;k++) {
  const outcome = Array.from({length:n},(_,i) => i<p)
  summaries.push(CanonicalJson.stringify(Trials.summarize(outcome,k)))
}
fingerprint("trials",summaries)

const baselineRows = [], reports = [], markdown = [], grades = []
const steps = ["y", "𐀀", "ﬀ", "x", "x"]
for (let i=0; i<48; i++) {
  const fields = {case:"a|b",scorer:"abcdefgh1234",scorerName:"top_1"}
  const records = Array.from({length:1+i%5},(_,j) => ({suite:"s",...fields,
    stepKey:steps[(i+2*j)%5],score:((i+j)%5)/4}))
  const observations = Array.from({length:1+(i*3)%7},(_,j) => ({kind:"score",...fields,at,
    stepKey:steps[(i+3*j+1)%5],score:((2*i+j)%5)/4}))
  if (i%4===0) observations.push({kind:"inconclusive",...fields,stepKey:"lost",at,reason:"offline\n|@user"})
  const run = {suite:"s",runId:"r",observations,cases:[{case:fields.case, observations}]}
  const base = {suite:"s",version:1,records}
  const report = await call(Regression.compare(base,run,{absolute:i%3===0 ? 0.25 : 0, relative:i%6===0 ? 0.5 : 0}))
  baselineRows.push(Baseline.write(base))
  reports.push(Report.json(report))
  markdown.push(Report.markdown(report))
  grades.push(Gate.ciGrade(await call(Gate.check(report,{mean:0.5,min:0.25,perCase:{"a|b":0.5}}))))
}
fingerprint("baselines",baselineRows)
fingerprint("reports",reports)
fingerprint("markdown",markdown)
fingerprint("grades",grades)
""")

print(r"""
const candidates = await call(Suite.make({name:"fixed",concurrency:3,
  cases:["a","b"].map(name => ({name,input:"default"})),
  bindings:[{appliesTo:target,scorer:exact,sampling:"all",groundTruth:"default"}]}))
const evaluated = []
for (const [initialPrompt,proposals,maxIterations,targetScore] of [
  ["no",["half"],4,0.5],["no",[],4,0],["half",["no","tie"],3,undefined],
  ["no",["half","yes"],3,1]]) {
  const result = await call(Optimize.run({suite:candidates, initialPrompt,maxIterations,targetScore,
    runIdPrefix:"try",at, propose:ctx => Effect.succeed(proposals[ctx.iteration-1]),
    evaluatePrompt:prompt => Cases.make(item => Effect.succeed({target,stepKey:item.name,latencyMs:0,
      output:prompt==="yes" || (prompt!=="no" && item.name==="a") ? "default" : "different"}))
  }).pipe(Effect.provideService(RunnerModule.Runner,batch)))
  evaluated.push([result._tag,result.bestPrompt,result.bestScore,result.bestRun.runId,
      result.history.map(item => [item.iteration,item.prompt,item.score,item.run.runId])])
}
fingerprint("optimization",evaluated)

const actuals = [7,4,5,9,1,1,1,1]
const sources = Array.from({length:13},(_,i) => ({
  key:{runId:"r:π",launchId:"x:y",attempt:i}, context:{provider:i===7 ? "offline" : "local",prompt:"fixed"},
  request:String(i), strategies:[],version:"1"}))
const outcomes = sources.slice(0,12).map((input,i) => ({key:input.key,
  status:i===11?"stopped":i===10?"running":i===9?"failed":"completed",
  actuals:i===8?{tokens:3}:{turns:actuals[i]}})).reverse()
const variants = ["turns","tokens","wall_seconds"].map(unit => ({name:unit,unit,budget:5,
  prompt:"fixed",modelId:"fixture",provider:"local",predict:(input,settings) => {
    if ("key" in input || input.context.provider !== settings.provider) throw new Error("leaked input")
    const i = Number(input.request)
    if (i===4) return Effect.fail(new Error("offline"))
    if (i===5) return Effect.succeed(undefined)
    return Effect.succeed([8,9,5,2,0,0,-1,0,3][i] ?? 0)
  }}))
const backtest = await call(EstimateBacktest.run(sources,outcomes,variants))
fingerprint("backtest",backtest.variants.map(row=>CanonicalJson.stringify(row)))
""")
