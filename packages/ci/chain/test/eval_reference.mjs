// Offline, synthetic-only differential. The caller supplies the reviewed
// draft files. Never read any real manifest, receipt or repository here.
import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const [script, suite, binary] = process.argv.slice(2)
if (!script || !suite) throw Error("Expected paths to chain-eval.mjs, ChainEval.test.ts and optionally smithers-ci")
const hash = value => createHash("sha256").update(value).digest("hex")
const json = JSON.stringify
assert.equal(hash(readFileSync(script)), "83f9ab9ad52d26e971402ac79c2e469701591521ffa18a486afd630f13bcab81")
assert.equal(hash(readFileSync(suite)), "9aa8320720ddb8b74a23e1b95bc74234df98228108870fc94daaa2718ce56ef8")
const ref = await import(pathToFileURL(resolve(script)).href)

const cases = []
const judgments = []
for (const profile of [undefined, "release"]) {
  for (const label of ["P10 recorder", "P10 [simulated] recorder"]) {
    for (const status of ["passed", "failed", "skipped", "todo"]) {
      for (const gap of [[], ["not collected"]]) {
        for (const failure of [[], ["no runner"]]) {
          const input = [{file: "fixture", name: label, status}]
          judgments.push(ref.verdictOf(input, [...gap, ...ref.releaseGaps(input,profile)], failure))
        }
      }
    }
  }
}
for (const status of [0, 1]) {
  for (const doc of ["ok 1 - ok", "not ok 1 - bad", "ok 1 - skip # SKIP absent", "not ok 1 - todo # TODO",
                     "    ok 1 - nested\nok 1 - a\nnot ok 2 - b", ""]) {
    for (const summary of ["", "1..2\n# tests 1\n# pass 1", "1..0\n# tests 0\n# pass 0", "1..2\n# tests 2\n# pass 0"]) {
      cases.push(ref.tapVerdict(status, doc + "\n" + summary + "\n", "node:x"))
    }
  }
}
const runners = []
for (const status of [0, 1]) for (const success of [true,false]) {
  for (const files of [[],[{name:"/pkg/a", status:"passed"}],[{name:"/pkg/a",status:"passed"},{name:"/pkg/b",status:"failed"}]]) {
    runners.push(ref.vitestFailures(status,{success, testResults:files},"/pkg"))
  }
}
const goldens = [
  ["case decisions",hash(json(judgments))], ["TAP",hash(json(cases))], ["Vitest",hash(json(runners))],
  ["mandatory floor list", hash(json(ref.FLOORS))],
]

const root = mkdtempSync(join(tmpdir(),"rrg-synthetic-"))
const baseline = new Map()
const evidence = join(root, "evidence")
const allRows = Array.from({length: 10000}, (_, i) => ({
  index: i+1, repo: "owner"+(i+1)+"/repo"+(i+1), sha: hash("commit "+(i+1)).slice(0,40),
}))
const pins = allRows.filter((_, i) => i % 10 === 0).map((row,i) => ({
  ...row, stratum: i < 100 ? "original" : "extension", sealed: i % 5 === 0,
}))
const binding = ref.pinsDigest(pins)
const roster = json(allRows)
const groups = json({primary:{}, leads:{}})
const manifest = {
  v: 1, campaign: "rrg-1000", evidence: "evidence", sandboxReceipt: "sandbox.json", audit: "audit.json",
  performance: "performance.json", recovery: "recovery.json", reviews: ["review-1.json","review-2.json"],
  frozen: {
    roster: {path: "roster.json", sha256: hash(roster)}, groups: {path: "groups.json", sha256: hash(groups)},
    candidate:"candidate-1", bundle:"bundle-1", sampler:"sampler-1", hardwareClass:"cloudflare-standard-4", seed: 20270101,
  },
  pins,
}
const receipt = (pin, i) => ({
  v: 1,index:pin.index,repo:pin.repo,sha:pin.sha,
  terminal: i < 50 ? "excluded" : i < 150 ? "refused" : i < 170 ? "crashed" : "completed",
  baselineRunnable:i >= 50, exclusion:i < 50 ? "non-linux" : null, cleanAttach:i >= 170,
  internalError:i >= 150 && i < 170, falseGreens:0,checkoutWrites:0,
  sandbox:{provider:"cloudflare",container:"cf-"+pin.index},
})
const report = (kind,fields) => json({v:1,kind,candidate:"candidate-1",pins:binding,...fields})
const pinFile = i => "evidence/"+pins[i].index+".json"
baseline.set("roster.json",roster)
baseline.set("groups.json",groups)
baseline.set("sandbox.json",json({v:1,kind:"sandbox-attestation",provider:"cloudflare",pins:binding,count:1000,
  hostSecrets:0,sharedCaches:0,cloneInsideContainer:true}))
baseline.set("audit.json",report("hack-audit",{perRepoHacks:0}))
baseline.set("performance.json",report("paired-performance",{wallTime:{lower95:1.18,upper95:1.42,repositories:950},
  runnerMs:{lower95:1.31,upper95:1.6,repositories:950},unexplainedCohortRegressions:0}))
baseline.set("recovery.json",report("incident-recovery",{incidents:40,recovered:36,safeHalted:4,unrecovered:0,lostValidPatches:0}))
baseline.set("review-1.json",report("R0",{reviewer:"opus",verdict:"RELEASE_APPROVED"}))
baseline.set("review-2.json",report("R0",{reviewer:"astra",verdict:"RELEASE_APPROVED"}))
pins.forEach((pin,i)=>baseline.set(pinFile(i),json(receipt(pin,i))))

let checked = 0
function compare(name, profile, change, hint) {
  const inputs = new Map(baseline)
  const current = structuredClone(manifest)
  const modify = (path, patch) => inputs.set(path,json({...JSON.parse(inputs.get(path)),...patch}))
  const attest = (simulated = false) => {
    const payload = pins.map((pin,i) => pin.index+" "+hash(inputs.get(pinFile(i)))).join("\n")
    modify("sandbox.json",{evidence:hash(payload),simulated})
  }
  change?.({inputs, current, modify, attest})
  const raw = json(current)
  for (const [file,body] of inputs) if (baseline.get(file) !== body) writeFileSync(join(root,file),body)
  writeFileSync(join(root,"manifest.json"),raw)
  const theirs = ref.campaign(join(root,"manifest.json"), {profile: profile === "release" ? "release" : undefined})
  for (const [file,body] of inputs) if (baseline.get(file) !== body) writeFileSync(join(root,file),baseline.get(file))
  const snapshot = json({manifest:raw, files:Array.from(inputs,([path,body])=>({path,body})).reverse()})
  const proc = spawnSync(resolve(binary),["factory","evaluate","--profile",profile],{
    cwd:root, input:snapshot, encoding:"utf8", timeout:45000, env:{LANG:"C"},
  })
  assert.equal(proc.status,theirs.exit,name+" "+proc.stderr+" "+proc.stdout.slice(0,200))
  const ours = JSON.parse(proc.stdout)
  assert.equal(ours.exit,theirs.exit,name)
  assert.equal(ours.passed,theirs.passed,name)
  assert.deepEqual(ours.failed,theirs.failed,name)
  if (hint) {
    for (const out of [ours,theirs]) assert.ok(out.missing.join("\n").includes(hint),name+" "+out.missing[0])
  } else {
    assert.deepEqual(ours.missing,theirs.missing,name)
  }
  // Preserve the Blood CLI contract: values are display strings, and
  // detailed total/sealed tallies are projected to upstream's small funnel.
  assert.deepEqual(ours.floors,theirs.floors.map(f=>({...f,value:String(f.value)})),name)
  if (theirs.exit === 2) {
    assert.equal(ours.funnel,null)
  } else {
    const f = ours.funnel.all
    assert.deepEqual({terminal:f.terminal,exclusions:f.exclusions,rawCleanAttach:f.cleanAttach+"/"+f.pins},theirs.funnel,name)
  }
  checked++
}

try {
  mkdirSync(evidence)
  for (const [name,body] of baseline) writeFileSync(join(root,name),body)
  goldens.push(["terminal bytes",ref.evidenceDigest(pins,evidence)])
  const expected = binary === "--print" ? "" : ["eval_tests.blood","campaign_profile_tests.blood"].map(file =>
    readFileSync(new URL("../src/"+file,import.meta.url),"utf8")).join("\n")
  for (const [name,value] of goldens) {
    console.log(name, value)
    if (binary !== "--print") assert.ok(expected.includes(json(value)),name)
  }
  if (binary && binary !== "--print") {
    compare("arithmetic","mechanics")
    compare("incomplete provenance","release")
    compare("synthetic false-claim branch","release",({attest})=>attest())
    compare("complete simulated markers","release",({modify,attest})=>{
      for (const name of ["audit.json","performance.json","recovery.json",...manifest.reviews,pinFile(7),pinFile(420)]) {
        modify(name,{simulated:true})
      }
      attest(true)
    })
    for (const mode of ["mechanics","release"]) {
      compare("byte binding "+mode,mode,({inputs,attest})=>{attest();inputs.set(pinFile(10),inputs.get(pinFile(10))+"\n")})
      compare("wrong type "+mode,mode,({modify})=>modify("sandbox.json",{simulated:"no"}))
      compare("null "+mode,mode,({modify})=>modify(pinFile(7),{simulated:null}))
      compare("duplicate field "+mode,mode,({inputs})=>{
        const name = "sandbox.json"
        inputs.set(name,inputs.get(name).replace('"hostSecrets":0','"hostSecrets":3,"host\\u0053ecrets":0'))
      })
    }
    const mutate = (name, file, patch) => compare(name,"mechanics",({modify})=>modify(file,patch))
    mutate("other pins","audit.json",{pins:"f".repeat(64)})
    mutate("other candidate","review-1.json",{candidate:"candidate-0"})
    mutate("invalid review","review-2.json",{verdict:"LGTM"})
    mutate("invalid terminal","evidence/1701.json",{terminal:"refused"})
    mutate("unknown pin field",pinFile(7),{attached:true})
    mutate("mistyped pin count",pinFile(8),{falseGreens:"0"})
    mutate("invalid flag",pinFile(4),{internalError:true})
    mutate("contradictory exclusion",pinFile(900),{exclusion:"paid-saas"})
    mutate("inverted interval","performance.json",{runnerMs:{lower95:1.5,upper95:1.4,repositories:900}})
    mutate("empty interval","performance.json",{runnerMs:{lower95:2,upper95:2,repositories:0}})
    mutate("missing lower","performance.json",{wallTime:{upper95:1.4,repositories:900}})
    mutate("inconsistent incident counts","recovery.json",{incidents:35})
    mutate("no incident","recovery.json",{incidents:0})
    compare("unknown manifest field","mechanics",({current})=>{current.extra=true})
    compare("truncated manifest","mechanics",({current})=>{current.pins.pop()},"999/1000 terminal rows")
    compare("wrong stratum","mechanics",({current})=>{current.pins[0].stratum="extension"},"outside the extension stratum")
    compare("other roster row","mechanics",({current})=>{current.pins[2].sha="0".repeat(40)},"is not roster row 21")
    compare("duplicate review","mechanics",({current})=>{current.reviews[1]=current.reviews[0]})
    compare("missing review","mechanics",({current})=>{current.reviews.pop()})
    compare("bad seed","mechanics",({current})=>{current.frozen.seed=1})
    compare("199 sealed","mechanics",({current,inputs})=>{
      current.pins[0].sealed=false
      const changed = ref.pinsDigest(current.pins)
      for (const key of ["sandbox.json","audit.json","performance.json","recovery.json",...manifest.reviews])
        inputs.set(key,inputs.get(key).replace(binding,changed))
    })
    mutate("false green",pinFile(500),{falseGreens:1})
    mutate("checkout writes",pinFile(600),{checkoutWrites:3})
    compare("clean boundary","mechanics",({modify})=>{
      for(let i=170;i<193;i++)modify(pinFile(i),{cleanAttach:false,terminal:"incomplete"})
    })
    mutate("errors",pinFile(170),{cleanAttach:false,terminal:"timed-out",internalError:true})
    mutate("per-repo hack","audit.json",{perRepoHacks:1})
    mutate("sandbox isolation","sandbox.json",{hostSecrets:1})
    mutate("wall speed","performance.json",{wallTime:{lower95:1,upper95:1.5,repositories:900}})
    mutate("runner speed","performance.json",{runnerMs:{lower95:0.97,upper95:1.5,repositories:900}})
    mutate("cohort regression","performance.json",{unexplainedCohortRegressions:1})
    mutate("unrecovered","recovery.json",{unrecovered:1,recovered:35})
    mutate("toFixed tie","recovery.json",{incidents:2000,recovered:3,safeHalted:0,unrecovered:1997})
    mutate("patch loss","recovery.json",{lostValidPatches:1})
    mutate("same reviewer","review-2.json",{reviewer:"  Opus "})
    for (const [first,second] of [["ΟΣ","ος"],["Ο\u0301Σ","ο\u0301ς"],[" ΟΣ\u0301 ","ος\u0301"],
                                   ["ΟΣΑ","οσα"],["ΟΣΑ","οςα"],["İ","i\u0307"],["Σ","ς"]]) {
      compare("reviewer identity "+first,"mechanics",({modify})=>{
        modify("review-1.json",{reviewer:first})
        modify("review-2.json",{reviewer:second})
      })
    }
    console.log(checked+" offline synthetic comparisons matched. No release evidence collected.")
  }
} finally {
  rmSync(root,{recursive:true,force:true})
}
