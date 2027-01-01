// Synthetic cases for the pinned Zod decoder. Each Blood check independently
// reconstructs all variants from one seed and compares the whole series.
import { createHash } from "node:crypto"
import * as Mythical from "./packages/rpc/src/Mythical.ts"
import * as LocalLsp from "./packages/rpc/src/LocalLsp.ts"
import * as LocalApp from "./packages/rpc/src/LocalApp.ts"
import * as Health from "./packages/rpc/src/Health.ts"
const schemas = {...Mythical, ...LocalLsp, ...LocalApp, ...Health}
const issue = {number:37,title:"Queue",url:" https://example.invalid/37 "}
const change = {changeId:"c",commitId:"d",title:"c",kind:"future",state:"pending",itemId:"i",issue:37,predecessor:"a"}
const plan = {title:"t",amends:["a"],inserts:[{after:"a",title:"fix"}],appends:0}
const integration = {kind:"fast-forward",conflict:{changeId:"c",paths:["file"]}}
const receipt = {check:"check",tier:"delivery",status:"failed",fault:"infra",commit:"a",runId:"r",durationMs:4567}
const checks = {state:"failed",failed:["check"],receipts:[receipt]}
const fault = {class:"policy",tag:"ask"}
const failure = {kind:"landing",fault:"dependency"}
const placement = {declared:{revision:"v",environment:"x",environmentDigest:"d",vcpus:1,memoryMiB:2,tools:[]},
  kind:"local",vcpus:1,memoryMiB:1024,imageId:"i",image:"base",closureHash:"h",imageRevision:"v",refusal:"no",reason:"low"}
const todo = {replans:0,veryHard:false,fault}
const route = {as:"feature",landed:"close"}
const pullRequest = {number:1,url:"https://example.invalid/p",state:"open",head:"h"}
const item = {id:"i",issue,state:"future",reason:"wait",attempt:0,lane:1,runs:{request:"a",vibe:"b",verify:"c"},
  plan,integration,checks,todo,route,humanEdited:false,reviewHeld:true,request:"ref",automerge:false,failure,placement,
  costNanos:Number.MAX_SAFE_INTEGER,pullRequest,dependsOn:[],updatedAt:"now",createdAt:"then"}
const account = {provider:"codex",label:"Test",count:1}
const lane = {index:0,workspaceId:"w",itemId:"i",state:"busy",startedAt:"2024-02-29T03:02:01.12345-08:00",account,seat:"s"}
const wiki = {state:"future",commit:"c",publishedCommit:"d",publishedAt:"now",pages:1,edited:0,attempt:1,runId:"r",error:"e"}
const stack = {repository:"r",state:"future",reason:"news",generation:17,tip:{changeId:"c",commitId:"d"},landedMain:"m",
  mainBehind:false,changes:[change],items:[item],lanes:[lane],limits:{maxParallel:9},
  lastError:"e",factoryState:"reconciled",factoryError:"f",updatedAt:"u",wiki}
const range = {line:1,character:1,endLine:3,endCharacter:4}
const file = {repoId:"r",path:"src/🔍.tsx"}
const diag = {...range,severity:"warning",message:"check",source:"fixture",code:"c"}
const location = {path:file.path,...range}
const hover = {contents:"text",truncated:false,range}
const diagnostics = {path:file.path,version:null,items:[diag],total:1,digest:"d"}
const server = {repoId:"r",language:"typescript",state:"starting"}
const workspace = {path:"src",title:"demo"}
const target = {label:"//src:demo",target:"demo",kinds:["test"],package:"//src",name:"demo",workspace:"a",summary:"s",featured:false}
const examples = {
  MythicalIssue:issue,MythicalChange:change,MythicalPlan:plan,MythicalIntegration:integration,MythicalReceipt:receipt,
  MythicalChecks:checks,MythicalFault:fault,MythicalFailure:failure,MythicalPlacement:placement,MythicalTodo:todo,
  MythicalTodoRoute:route,MythicalPullRequest:pullRequest,MythicalItem:item,MythicalAccount:account,MythicalLane:lane,
  MythicalWiki:wiki,MythicalStack:stack,MythicalEvent:{generation:9,kind:"item",itemId:"i"},MythicalConfig:{maxParallel:8},
  MythicalLaneSubmission:{workspaceId:"w",base:"a".repeat(40),source:"b".repeat(40),requestRunId:"r",summary:"Fix"},
  LspRange:range,LspPositionRequest:{...file,line:1,character:1},LspFileRequest:file,LspDiagnostic:diag,
  LspLocation:location,LspHover:hover,LspHoverResponse:{hover,digest:"d"},
  LspDefinitionResponse:{locations:[location],total:3,omitted:2,digest:"d"},
  LspDiagnosticsResponse:diagnostics,LspDiagnosticsMessage:{type:"lsp.diagnostics",repoId:"r",...diagnostics},
  LspServerStatus:server,LspServersResponse:{servers:[server]},LspErrorResponse:{error:{code:"missing",message:"m",install:"tip"}},
  Harness:{id:"opencode-cerebras",displayName:"test",binary:null,version:null,status:"binary-only",account:{email:"example",label:"x"},
    launch:{argv:["demo"]},models:{suggestions:[],listable:false}},
  RepoWorkspace:workspace,Repo:{id:"r",path:"p",name:"demo",git:{branch:"main",remote:null},
    jj:{changeId:"x",commitId:"y",ahead:0,bookmark:null},warnings:[],
    smithers:{detected:true,workspaceFile:null,declarationFiles:["m"],reason:"ok",workspaces:[workspace]}},
  RepoFileEntry:{name:"src",kind:"dir"},TargetDefinition:target,Target:{...target,id:"t"},
  StatusRollup:{subjectId:"s",state:"waiting-approval",activity:"needs-input",health:"awaiting-human",
    attention:"awaiting-approval",freshness:"fresh",reason:"awaiting-reply",
    provenance:{checkerId:"c",monitorId:"m",observedAt:0,expiresAt:1,evidenceSeq:2,incarnation:"u",version:3},updatedAt:4}
}

let count = 0
console.log("namespace smithers.rpc;\n\n// Generated by test/schemas.ts against the pinned contract package.")
for(const [name,input] of Object.entries(examples)) {
  const schema = schemas[(name+"Schema") as keyof typeof schemas] as {safeParse(value: unknown): {success:boolean,data?:unknown}}
  if (!schema.safeParse(input).success) throw Error("invalid reference seed for "+name)
  const cases: unknown[] = [input, {...input, future:true}]
  for(const key of Object.keys(input)) {
    const remaining = Object.fromEntries(Object.entries(input).filter(([k])=>k!==key))
    cases.push(remaining)
    for (const bad of [null,{},-1]) cases.push({...remaining,[key]:bad})
  }
  const outputs = cases.map(value=>{
    const parsed=schema.safeParse(value)
    return parsed.success ? JSON.stringify(parsed.data) : "!"
  })
  const hash=createHash("sha256").update(outputs.join("\n")).digest("hex")
  count += cases.length
  console.log('\ntest "pinned '+name+' and '+(cases.length-1)+' field variants" {')
  console.log('    let seed = r##"'+JSON.stringify(input)+'"##')
  console.log('    assert exercise<'+name+'>(seed, "'+hash+'")\n}')
}
console.log("\n// "+count+" cases across "+Object.keys(examples).length+" records.")
