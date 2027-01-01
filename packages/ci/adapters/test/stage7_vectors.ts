// Same state and rows as line_state() and mixed_run(). All identities
// come from the reference projections, including the declassified warm run.
const hex = (ch) => ch.repeat(64)
const rules = digestOf(["rules", "v1"])
const graph = digestOf({
  inventory:"inv", rulesVersion:rules,
  units:[{id:"u",rule:"shell",attrs:"attrs",deps:[],inputs:"in",outputs:"out",boundary:"hard",capabilities:"cap"}],
  required:[{id:"required",origin:{source:"ci.yml",job:"test",event:"push",matrixTyped:"m",step:"run",machine:"linux",requiredBy:["main"]},
    condition:"yes",conditionProof:null,units:["u"],equivalence:null,blocker:null}],
  labels:"lbl", declarations:[], deterministicEdges:digestOf([])
})
const context = {
  subject:{lineage:digestOf(["lineage","tenant","repo","main"]),epoch:2,oid:"c1",tree:"t1",parents:[],
    obligations:"o", graph, plan:"plan",inputs:"inputs",tools:"tools",platform:"platform",env:"env",
    rules,trust:digestOf(["trust","default"])},
  required:["required"],fresh:true,issuer:"host",issuedSeq:9,observed:new Map([["u","in"]]),proofs:[]
}
const sample = {cold:true,cacheReads:0,ok:true,receipt:hex("5"),request:hex("4"),session:"s",lookups:[],
  targets:[{label:"//:u",inputs:hex("b"),key:hex("a"),status:"passed_fresh",outputs:hex("c"),witness:hex("d")}]}
const mixed = {...sample,cold:false,ok:false,targets:[...sample.targets,
  ...["//:zzz","//pkg:local:zz","//:cancel","skipped","//:aaa"].map((label,i)=>({
    label,key:hex(String(i)),inputs:hex("b"),status:["failed","reused","cancelled","skipped","failed"][i],
    outputs:i===1?hex("f"):null,witness:null
  }))]
}
for (const input of [sample, mixed]) {
  const p = proofOf(input,context)
  console.log("proof",p.id,"payload",digestOf(p))
}
const cases = []
const exits = [null, 0, 7]
for (const first of Object.values(evidenceStatuses)) {
  for (const last of Object.values(evidenceStatuses)) {
    for (const a of exits) for (const b of exits) {
      const attempts = [{attempt:1,status:first,exitCode:a,durationMs:1},{attempt:2,status:last,exitCode:b,durationMs:2}]
      const reason = attemptsProblem(last,attempts)
      if (reason !== undefined) cases.push([reason,[],0])
      else {
        const row = attemptsOf({attempts,status:last})
        cases.push([null,row.tries,row.exit])
      }
    }
  }
}
console.log("attempts",cases.length,digestOf(cases))
console.log("environment",coldEnvironment({GOCACHE:"old",LANG:"C"},"/private/scope"))
const tap = make()
const results = []
function report(label,status,key,planned,extra={}) {
  const row = {label,key:hex(key),status,target:"shell",durationMs:5,...extra}
  results.push({...row,evidence:tap.of(row,planned)})
}
tap.lookedUp("a","miss",hex("1"))
tap.discarded("a",{status:"failed",exitCode:17,durationMs:2})
tap.discarded("a",{status:"cancelled",exitCode:null,durationMs:1.5})
tap.stored("a",hex("2"),"settled")
report("a","ran","a",{keyPreview:hex("b"),dependencies:["b","unknown"]},{notReused:"inputs changed;   key abcdef0123456789\nin 雪"})
tap.lookedUp("b","hit",hex("3"),"replay")
report("b","hit","c")
tap.lookedUp("c","hit",hex("4"),"stale")
tap.publicationFenced("c",hex("6"))
tap.stored("c",hex("7"),"before fence")
tap.publicationFenced("c",hex("5"))
report("c","ran","d")
tap.lookedUp("d","miss",hex("6"))
tap.discarded("d",{status:"failed",exitCode:null,durationMs:8})
tap.exited("d",42)
tap.exited("d",null)
report("d","failed","6")
report("e","skipped","e",{cacheable:false})
report("f","cancelled","f")
const run = ledger({session:"scope",request:"request",cold:false,patterns:["a"],receipt:"receipt",
  summary:{verb:"test",ok:false,results,cacheReads:4}})
if (evidenceProblem(run)) throw Error(evidenceProblem(run))
console.log("ledger",digestOf(run),"targets",digestOf(run.targets),"lookups",digestOf(run.lookups))
console.log("integer keys", digestOf({"雪":[{"10":2,"2":1,"!":null,"02":0,"4294967294":true,"4294967295":false}],"z":1e-9}))
