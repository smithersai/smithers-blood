// Read-only pinned TypeScript oracle. No fixture starts a transport.
import {createHash} from "node:crypto"
import * as M from "./packages/rpc/src/Mythical.ts"
import * as R from "./packages/rpc/src/Refusal.ts"
import * as N from "./packages/rpc/src/NativeFailureCodes.ts"
import * as W from "./packages/rpc/src/WorkerFailureCodes.ts"
import * as P from "./packages/rpc/src/PlueFailureCodes.ts"
function check(name: string, rows: unknown[]) {
  // Compare f64 retry seconds by numeric value, including nested stored replies.
  const canonical = (_: string, value: any) => value && typeof value === "object" && !Array.isArray(value)
    ? Object.fromEntries(Object.keys(value).sort().map(k => [k,value[k]])) : value
  const data = rows.map(value => JSON.stringify(value ?? null, name === "fallbacks" ? canonical : undefined)).join("\n")
  console.log(name, createHash("sha256").update(data).digest("hex"), rows.length)
}

const segments = ["", ".", "..", "a", "猫/😀", "{repo}", "?%'!~*()", "#/:\t"]
const routes: unknown[] = []
for (const [key, template] of Object.entries(M.MYTHICAL_ROUTES)) {
  routes.push([key, template])
  for (const owner of segments) for (const repo of segments) for (const id of segments) {
    try {
      routes.push(M.mythicalRoute(key as keyof typeof M.MYTHICAL_ROUTES, owner, repo, id))
    } catch (error) {
      if (!(error instanceof M.MythicalRouteSegmentInvalid)) throw error
      routes.push(error.segment)
    }
  }
}
check("routes", routes)

const decisions: unknown[] = []
for (const as of ["implement","close","feature","bug"] as const)
  for (const landed of [undefined,"change","close"] as const)
    decisions.push(M.isMythicalMisroute({as,landed}))
for (const state of ["queued","skipped","declined","cancelled","running","delivering","integrating","verifying",
  "proposing","waiting","proposed","landed","rejected","retrying","blocked","future"])
  decisions.push(M.isSettledItemState(M.MythicalItemStateSchema.parse(state)))
for (const kind of [undefined,"","darwin"]) for (const image of [undefined,"","x"])
  decisions.push(M.mythicalMachine({declared:{},kind,image}))
for (const durationMs of [0, 999, 1000, 59999, 60000, 61001, 3599999, 3600000, 3666239, 72300000, 9007199254740991])
  decisions.push(M.mythicalReceiptDuration({check:"", tier:"fast", status:"passed",commit:"",durationMs}))
check("decisions", decisions)

const codes = [...W.WORKER_FAILURE_CODES, ...N.NATIVE_ROUTE_CODES.map(N.nativeWireCode), ...P.PLUE_FAILURE_CODES]
function refusal(input:R.RefusalInput) {
  const r = R.refusalOf(input)
  const stored = R.storedRefusal(r)
  return [r, stored, R.refusalFromStored(stored), R.mayAutoRetry(r), R.isCapacityRefusal(r)]
}
check("codes", codes.map(code => refusal({body:{code},status:R.refusalEntry(code)!.status,message:"safe"})))
const fallbacks: unknown[] = []
for (const status of [null, 400, 401, 404, 429, 500, 501, 502, 503, 504, 599]) {
  for (const body of [null, [], {code:"  other  ",fault:"wait",origin:"local",retry_after:1.01},
    {code:"no_capacity", origin:"other", fault:"future",retry_after:844,plan_key:" pro ",limit_kind:"a",upgrade_plan_key:"b"},
    {code:"native_invalid_request", origin:"client",fault:"user"}, {code:"  ",retry_after:-1}])
    for (const retryAfterSeconds of [null, 0, 2.1])
      fallbacks.push(refusal({body,status,message:"safe",retryAfterSeconds}))
}
check("fallbacks", fallbacks)
check("headers", ["", " 2 ", "0", "-1", "3.50", "1.00", "+24", "1e2", "NaN", "Infinity", "x", "0x10","0B101","0o10",
  " Fri, 01 Jan 2027 12:00:00 GMT"].map(raw => R.retryAfterHeader({get: () => raw})))

import * as F from "./packages/rpc/src/FileRead.ts"
import * as D from "./packages/rpc/src/FileList.ts"
import * as L from "./packages/rpc/src/LocalLsp.ts"
import * as A from "./packages/rpc/src/LocalApp.ts"
const files: unknown[] = []
for (const path of ["", "a", "a/b:1", "a:4:2", "a:1:2:3", "🪺:03", "a:0", ":3", "--ref", "x:9007199254740992",
  "a b", "a'b", "a\\b", "a\nb", "\"a:2\"", "'a:2'", "'no", "\"no\"end", "\"a\\tb\"", "\"a\\qb\""]) {
  const quoted = F.fileArgs(path,"o/r","--ref","r 1")
  for (const text of [path," "+path+" o/r",path+" --ref",path+" --ref abc",path+" o/r --ref abc",quoted]) {
    const read = F.parseFileReadArgs(text), list = D.parseFileListArgs(text)
    files.push(["error" in read ? read.error : read.payload,"error" in list ? list.error : list.payload,quoted])
  }
}
check("files", files)
const cards: unknown[] = []
const repo="o-r/q%r", path="f@1%40"
const readAt={changeId:null,commitId:"c",source:"head" as const}
for (const ref of [undefined,"main"]) {
  for (const binary of [false,true]) for (const content of ["abc","x".repeat(16383)+"🍋y","🌲".repeat(8192)]) {
    cards.push(F.fileReadCard({repo,path,content,binary,ref,readAt,line:2,column:3},7,9))
  }
  for (const truncated of [false,true]) for (const folder of ["",path]) {
    const entries=[{name:"z",kind:"file" as const},{name:"d",kind:"dir" as const},{name:"a",kind:"file" as const}]
    cards.push(D.fileListCard({repo,path:folder,ref,entries,truncated,readAt},7,9))
  }
}
for (const n of [0, 1, 400, 402]) for (const truncated of [false,true])
  cards.push(D.listingValue("o/r","",Array.from({length:n},()=>({name:"m\nn",kind:"file" as const})),truncated))
check("cards", cards)

const paths = ["","/x","x/",".","..","./a.ts","a//b","a/../b","x.TS","x.cts","a.mJs","d.jsx","a.tsx","a/b.cjs",
  "🦔.mts","file.js","a.ts/dir","a\t.ts","a\\p.ts","a:n","x.ts\n","x"+String.fromCharCode(127),"😀".repeat(2048),"😀".repeat(2049),"😀".repeat(4096),"😀".repeat(4097)]
const lsp: unknown[] = []
for (const path of paths) {
  lsp.push(L.lspLanguageFor(path),L.LspFileRequestSchema.safeParse({repoId:"r",path}).success,A.splitLabel(path))
}
for (const len of [0,127,128,129,256,257,2047,2048,2049,4096,4097,16384,16385]) {
  const contents = "👋".repeat(len)
  lsp.push(L.LspHoverSchema.safeParse({contents,truncated:false}).success,A.HarnessSchema.shape.account.safeParse({email:contents}).success,
    M.MythicalLaneSubmissionSchema.shape.summary.safeParse(contents).success)
}
check("paths",lsp)
