"""Emit a local Bun oracle. Guest script strings are parsed as data only."""

import json
from pathlib import Path
import re
from subprocess import check_output
import sys

REV = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
def verify():
    # Keep the reference program independent of the expected Blood fixtures.
    labels = {"success", "shape", "unknown", "deny", "ask", "error", "park", "nested",
              "steer", "noLinks", "noCalls", "tree", "limit", "contract", "child", "descend",
              "childAsk", "childGranted", "childQuota", "childPark", "childDepth", "childConfig"}
    found = {}
    cuts = None
    for line in sys.stdin:
        if line.startswith("prefixes "):
            cuts = json.loads(line.split(" ", 2)[2])
            continue
        tokens = line.split()
        if not tokens or tokens[0] not in labels or tokens[0] in found:
            raise ValueError("unexpected or duplicate reference row")
        found[tokens[0]] = tokens[-1]
    code = Path(__file__).resolve().parents[1] / "src"
    fixtures = "".join((code / name).read_text() for name in ("reference_tests.blood", "subchains_tests.blood"))
    actual = set(re.findall(r'"([0-9a-f]{64})"', fixtures))
    if set(found) != labels or len(actual) != len(labels) or set(found.values()) != actual:
        raise ValueError("trace or contract digest differs from the pinned Blood tests")
    expected = [[int(n < 5) + int(n < 9), int(n < 2) + int(n < 6)] for n in range(11)]
    if cuts != expected:
        raise ValueError("remaining handler or author work differs on restart")
    print("verified 21 full traces, 1 child contract and 11 restart prefixes")


if sys.argv[1] == "--check":
    verify()
    sys.exit(0)

REPO = Path(sys.argv[1])
CHAIN = "packages/smithers/agent/chain/src"
CANONICAL = "packages/smithers/flows/canonical/src/internal"


def read(name, root=CHAIN):
    source = check_output(["git", "-C", REPO, "show", f"{REV}:{root}/{name}.ts"], text=True)
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    source = re.sub(r"^import .*$", "", source, flags=re.M)
    source = source.replace("= <A>(", "= <A,>(").replace("= <E>(", "= <E,>(")
    return re.sub("^export ", "", source, flags=re.M)


def module(name, exports, source=None):
    text = read(name) if source is None else source
    print(f"const {name} = (() => {{\n{text}\nreturn {{ {exports} }} }})()")


for lib in ["Clock", "Context", "Effect", "Fiber", "Layer", "Option", "Random", "Ref", "Result", "Schema"]:
    print(f'import * as {lib} from "effect/{lib}"')
print("const canonicalize = (() => {")
for name in ["describe", "slotFailure", "nativeBrand", "canonicalize"]:
    print(read(name, CANONICAL))
print("return canonicalize })()")
print("""
const sha = text => new Bun.CryptoHasher("sha256").update(text).digest("hex")
const Digest = { canonical: canonicalize, digest: sha }
""")
module("Unicode", "prefix, isWellFormed, toWellFormed", read("internal/unicode"))
print("const {prefix, isWellFormed, toWellFormed} = Unicode")
module("Script", "make, Script, extract")
module("CallKey", "make, CallKey, LinkId, Ordinal, harnessDigest")
module("Observation", "make, render, Observation")
module("Outcome", "Done, To, Park, Outcome, done, to, park")
module("Event", "Event, inChain, linkCount, terminal, authored, settled, rejected, observations, steeringLines, steeredOrdinals")
module("AuthorDeclaration", "authorName, authorDescription, authorCapability, authorDigest")
module("Author", "Author, contextOf, make")
module("Steering", "Steering, make, layerMemory")
module("Catalog", "Catalog, CallError, layer, entryDigest, system, make, withSystem")
module("Journal", "Journal, JournalError, layerMemory")
module("JsonBoundary", "jsonBoundary, failureMessage")
# Only port declarations and service constructors, never the JS interpreter.
module("ScriptRunner", "ScriptRunner, ScriptFailure, make", read("ScriptRunner").split("interface Pending")[0])
module("Authorize", "Authorize, AuthorizeError, make", read("Authorize").split("const claimPattern =")[0])
print(read("internal/childRun"))
print(read("internal/ChildRunError"))
module("Chain", "run")
module("SubChains", "make, contractDigest")

print(r"""
// Feed the actual Chain.run a deterministic typed script port and offline
// handlers. Never evaluate a guest program or initiate network activity.
const runner = ScriptRunner.make({run:(script,call)=>Effect.gen(function*(){
  const plan = JSON.parse(script.text)
  const replies = []
  for (const item of plan.calls) replies.push(yield* call(item))
  switch (plan.finish._tag) {
    case "Results": return Outcome.done(replies)
    case "Reply": return Outcome.done(replies[plan.finish.index])
    case "Authored": return Outcome.to(replies[plan.finish.index])
    case "Park": return Outcome.park(plan.finish.reason.code,plan.finish.reason.message)
    case "Done": return Outcome.done(plan.finish.value)
    default: throw new Error("unexpected fixture")
  }
})})
const fence = String.fromCharCode(96).repeat(3)
const flow = plan => fence+"flow\n"+JSON.stringify(plan)+"\n"+fence
const read = {name:"repo/read",payload:"src/a"}
const first = {calls:[read],finish:{_tag:"Reply",index:0}}
const done = {calls:[],finish:{_tag:"Done",value:"recovered"}}
const child = {calls:[read,{name:"author",payload:{context:["nested"]}}],finish:{_tag:"Authored",index:1}}
const unknown = {calls:[{name:"missing",payload:null}],finish:{_tag:"Results"}}
const park = {calls:[],finish:{_tag:"Park",reason:{code:"approval",message:"manual"}}}
async function drive(mode, options, scripts, seed=[], messages=[], tree) {
  let invokes = 0
  const prompts = []
  const entry = {name:"repo/read", description:"read one file from the workspace", capabilities:["fs:read:src/**"],
    handler:(payload,slot)=>Effect.suspend(()=>{
      invokes++
      if (mode==="error") return Effect.fail(new Catalog.CallError({name:"repo/read",message:"offline"}))
      return Effect.succeed(payload)
    })}
  const author = Author.make({author:input=>Effect.sync(()=>{
    prompts.push(input.context)
    const script = scripts.shift()
    if (script===undefined) throw new Error("fixture exhausted")
    return typeof script==="string" ? script : flow(script)
  })})
  const policy = Authorize.make({authorize:req=>req.name==="repo/read" && (mode==="deny"||mode==="ask")
    ? Effect.fail(new Authorize.AuthorizeError({code:mode==="deny"?"denied":"approval_required",message:"policy"}))
    : Effect.void})
  const result = await Effect.runPromise(Effect.gen(function*(){
    const journal = yield* Journal.Journal
    const catalog = tree ? yield* SubChains.make({entries:[entry],...tree}) : Catalog.make([entry])
    const outcome = yield* Chain.run({goal:"g",...options}).pipe(Effect.provideService(Catalog.Catalog)(catalog))
    const events = (yield* journal.read).map(Schema.encodeSync(Event.Event))
    return {outcome,events}
  }).pipe(Effect.provide(Layer.mergeAll(
    Journal.layerMemory(seed), Steering.layerMemory(messages),
    Layer.succeed(Authorize.Authorize)(policy), Layer.succeed(Author.Author)(author),
    Layer.succeed(ScriptRunner.ScriptRunner)(runner)))))
  return {...result, invokes, prompts}
}
const rows=[]
for (const [name,mode,opts,plans,messages] of [
  ["success","",{},[first]], ["shape","",{},["bad",first]], ["unknown","",{},[unknown,done]],
  ["deny","deny",{},[first,done]], ["ask","ask",{},[first]], ["error","error",{},[first,done]],
  ["park","",{},[park]], ["nested","",{},[child,first]],
  ["steer","",{chain:"team",context:["extra"],envelope:{x:"🧭"}},["bad",first],["watch"]],
  ["noLinks","",{maxLinks:0},[]], ["noCalls","",{maxCallsPerLink:0},[]],
  ["tree","",{maxTotalCalls:1},[first]], ["limit","",{maxLinks:1},[first]],
]) {
  const result=await drive(mode,opts,plans,[],messages)
  console.log(name,result.events.length,sha(canonicalize(result)))
  rows.push(result)
}
const completed=rows[7]
const cuts=[]
for(let n=0;n<=completed.events.length;n++){
  const seed=completed.events.slice(0,n)
  const attempts=seed.filter(e=>e._tag==="CallSettled" && e.name==="author").length
  const result=await drive("",{},[child,first].slice(attempts),seed)
  if(canonicalize(result.events)!==canonicalize(completed.events)) throw new Error("prefix divergence")
  cuts.push([result.invokes,result.prompts.length])
}
console.log("prefixes",cuts.length,JSON.stringify(cuts))

const spawn = {calls:[{name:"agent",payload:{goal:"find",context:["inside"]}}],finish:{_tag:"Reply",index:0}}
console.log("contract",SubChains.contractDigest({entries:[]}))
for (const [name,mode,opts,plans,tree] of [
  ["child","",{chain:"team"},[spawn,first],{}],
  ["descend","",{},[spawn,spawn,first],{}],
  ["childAsk","ask",{},[spawn,first],{}],
  ["childQuota","",{maxTotalCalls:2},[spawn],{}],
  ["childPark","",{},[spawn,park],{}],
  ["childDepth","",{},[spawn,done],{maxDepth:0}],
  ["childConfig","",{},[spawn],{prefix:"x",maxLinks:0,maxCallsPerLink:3}],
]) {
  const result = await drive(mode,opts,plans,[],[],tree)
  console.log(name,result.events.length,sha(canonicalize(result)))
  if (name==="childAsk") {
    const granted = await drive("",opts,[],result.events,[],tree)
    console.log("childGranted",granted.events.length,sha(canonicalize(granted)))
  }
}
""")
