// Test reference only. Run from a fresh archive of the pinned Smithers commit.
import { createHash } from "node:crypto"
import * as Schema from "effect/Schema"
import * as E from "effect/Effect"
import * as FS from "effect/FileSystem"
import * as P from "effect/Path"
import * as O from "effect/Option"
import * as Scan from "./packages/smithers/migrate/src/Scan.ts"
import * as Report from "./packages/smithers/migrate/src/Report.ts"
import * as Mapping from "./packages/smithers/migrate/src/Mapping.ts"
import * as Constructs from "./packages/smithers/migrate/src/Constructs.ts"
import * as Detect from "./packages/smithers/migrate/src/Detect.ts"
import * as Sqlite from "./packages/smithers/migrate/src/SqliteStore.ts"
import * as RunState from "./packages/smithers/migrate/src/RunState.ts"
import * as Units from "./packages/smithers/migrate/src/Units.ts"

const hash = (value: string) => createHash("sha256").update(value).digest("hex")
const print = (key: string, value: unknown) => {
  const json = typeof value === "string" ? value : JSON.stringify(value)
  console.log(key, hash(json), Buffer.byteLength(json))
  if (process.argv.includes("--dump=" + key)) console.log(json)
}

const root = "/demo"
const fixture = {
  "package.json": JSON.stringify({
    packageManager: "pnpm@10", dependencies: { smthrs: "0.35.0", "@smthrs/agents": "workspace:*", effect: "4.1.1", zod: "^4" },
    scripts: { test: "vitest run" }
  }),
  "tsconfig.json": JSON.stringify({compilerOptions: {jsx:"react-jsx", jsxImportSource:"smthrs"}}),
  ".smithers/workflows/a.tsx": [
    'import { Task as T, CodexAgent, Timer } from "smthrs"',
    'import "./b"',
    'import "../components/shared"',
    'import { memory } from "smthrs/memory"',
    'const agent = new CodexAgent({model:"offline"})',
    'export default <T id="start" cache agent={agent}><Timer duration={100}/></T>'
  ].join("\n"),
  ".smithers/workflows/b.tsx": [
    'import * as S from "smithers-orchestrator"',
    'import "../components/shared"',
    'export default <S.Task hijack id="end"/>'
  ].join("\n"),
  ".smithers/components/shared.tsx": [
    'import { Approval, Signal } from "smthrs"',
    'export const form = <Approval request="Keep?"><Signal event="ok"/></Approval>'
  ].join("\n"),
  "yarn.lock": "",
  ".gitignore": "",
  "dprint.json": "{}"
}

// Virtual filesystem with no backing repository, host HOME or process environment.
const files = new Map(Object.entries(fixture).map(([name, text]) => [root + "/" + name, text]))
const children = (dir: string) => Array.from(new Set([...files.keys()].filter(p => p.startsWith(dir+"/"))
  .map(p => p.slice(dir.length+1).split("/")[0])))
const fs = FS.makeNoop({
  readDirectory: path => E.succeed(children(path)),
  readLink: () => E.fail("not a symlink" as never),
  readFileString: path => E.succeed(files.get(path)!),
  realPath: path => E.succeed(path), exists: path => E.succeed(files.has(path) || children(path).length > 0),
  stat: path => files.has(path) || children(path).length > 0
    ? E.succeed({type: files.has(path) ? "File" : "Directory", size: (files.get(path) ?? "").length, mtime: O.none()} as FS.File.Info)
    : E.fail("absent" as never)
})
const scan = await E.runPromise(Scan.scan(root,{runState:{now:700000}}).pipe(
  E.provideService(FS.FileSystem, fs), E.provide(P.layer)
))
print("report", Report.toJson(Scan.toReport(scan,"plan","fixed")))
print("units", scan.units.map(({id,kind,sources,targets,unsafe,notes,verification}) =>
  ({id,kind,sources,targets,unsafe,notes,verification})))
print("rows", Mapping.rows)
print("aliases", [...Constructs.subpathOf].sort(([a],[b])=>a<b?-1:a>b?1:0).map(([key])=>[key,Mapping.byImport(key)?.construct]))
const hits = Mapping.rows.flatMap(({construct}) =>
  [[],["..."],["maxIterations","cache","hijack","priority","skipIf","reason","failurePolicy","every","mode"]]
    .map(props => ({construct,props,detail:{maxIterations:"Infinity"},file:"f",line:1,column:1})))
print("classes", hits.map(hit=>Mapping.classifyWithReason(hit)))
print("decisions", Schema.encodeSync(Schema.Array(Report.MappingDecision))(Scan.decisions(hits)))
print("packages", ["smthrs","smithers-orchestrator","smithers","@smithers/core","@smithers-orchestrator/a",
  "@smthrs/agents","@smthrs/flow","other"].flatMap(name => ["0","^0.35.0","~0.4","<1","<=1.0.0","1.0.0-beta",
    "1.2.3","workspace:*","link:../a","file:a","npm:smthrs@2","npm:@smthrs/flow@^0","latest","*"]
  .map(version=>Detect.classifyPackage(name,version)??"")))


print("markdown", Report.toMarkdown(Scan.toReport(scan,"plan","fixed")))
// A supplied read adapter describes a historical SQLite query result. No DB
// file is opened, and no command or migration is ever attempted.
files.set(root + "/.smithers/smithers.db", "")
const rows = [
  ["a","running",100000], ["b","running",99999], ["c","waiting",null],
  ["d","finished",700000], ["e","cancelled",null], ["f","continued",null], ["g","failed",700000],
  ["h","running",800000]
].map(([run_id,status,heartbeat_at_ms])=>({run_id,workflow_name:"main", status, heartbeat_at_ms}))
const sqlite = {
  read: (_file, use) => E.sync(() => use((sql,...params) => {
    if (sql.includes("sqlite_master")) return [{name:"_smithers_runs"},{name:"_smithers_schema_migrations"}]
    if (sql.includes("maxId")) return [{count:3,maxId:"last"}]
    if (sql.includes("GROUP BY")) return [...new Set(rows.map(row=>row.status))].sort()
      .map(status=>({status,count:rows.filter(item=>item.status===status).length}))
    if (sql.includes("NOT IN")) return rows.filter(row=>!params.includes(row.status))
    throw Error(sql)
  })),
  lock: () => E.die("a scan tried to lock the project")
} satisfies Sqlite.Service
const evidence = await E.runPromise(RunState.scan(root,scan.detection,{now:700000}).pipe(
  E.provideService(FS.FileSystem,fs), E.provideService(Sqlite.SqliteStore,sqlite), E.provide(P.layer)
))
print("state", Report.runState(evidence))
const partial = Scan.toReport({...scan,runState:evidence},"apply","fixed")
const unit = {
  ...partial.units[2]!,status:"failed" as const,
  checkpoint:{vcs:"git" as const,ref:"fixture",restore:"fixture | restore"},
  changedFiles:[{path:"z",change:"deleted" as const,bytes:12},{path:"a",change:"added" as const,bytes:31}],
  verification:{typecheck:[{command:"typecheck",exitCode:1,durationMs:3,stdoutTail:"",stderrTail:"synthetic"}]},
  decisions:[{construct:"Task",choice:"inspect",reason:"defer|note\ncontinued",file:"a.tsx",line:9}],
  repairRounds:1,durationMs:100
}
const failed = Report.finalize(Report.withUnit(partial,unit))
print("failed", Report.toJson(failed))
print("failedMarkdown", Report.toMarkdown(failed))
const cases = []
for (const mode of ["scan","plan","apply"] as const) {
  for (const verdict of ["clean","history-only","blocked"] as const) {
    for (const status of ["planned","skipped","blocked","migrated","failed"] as const) {
      for (const acknowledgeRunState of [false,true]) {
        const base = Report.empty(root,mode,"fixed")
        const report = Report.withUnit(new Report.MigrationReport({...base,runState:{...base.runState,verdict}}),{
          ...partial.units[0]!,status
        })
        cases.push(Report.toJson(Report.finalize(report,{acknowledgeRunState})))
      }
    }
  }
}
print("statuses",cases.join(""))

const edges = []
const workflows = ["😀", "b", "a", "\ue000"].map(path => ({path}))
for (let i=0;i<workflows.length;i++) for (let j=0;j<workflows.length;j++) {
  if (i===j) continue
  edges.push({file:workflows[i].path,specifier:workflows[j].path,kind:"relative"})
}
const orders=[]
for(let mask=0; mask<4096; mask+=17) {
  const {ordered,cycles}=Units.orderWorkflows(workflows,edges.filter((_,index)=>mask&(1<<index)))
  orders.push({ordered:ordered.map(entry=>entry.path),cycles})
}
print("orders",orders)
print("roots",RunState.roots(evidence))

files.set(root+"/package.json",JSON.stringify({scripts:{build:"SMITHERS_MODE=REDACTED npx smthrs smithers up --mcp"}}))
files.set(root+"/steps.sh", "smithers retry-task\napps/cli/src/index.js --mcp\nSMITHERS_WORK=REDACTED pnpm dlx smithers-orchestrator")
files.set(root+"/README.md", "SMITHERS_WORK=REDACTED smithers workflow\nsmithers workflow-missing")
const discovered = await E.runPromise(Detect.scan(root).pipe(E.provideService(FS.FileSystem,fs), E.provide(P.layer)))
print("scripts", Report.project(discovered).scripts)

const tags = ["Task","Approval","ApprovalGate","Timer","Loop","Parallel","Signal","WaitForEvent"]
const attrs = ["", " {...props}", " mode=\"select\"", " every=\"3m\"", " duration=\"250ms\"",
  " request=\"Review\"", " event=\"ready\"", " priority={2}", " maxIterations={Infinity}", " hijack", " cache"]
const source = [
  'import {' + tags.join(",") + '} from "smthrs"',
  'const s = "<Task hijack/>" // <Task hijack/>',
  ...tags.flatMap(tag => attrs.map(props => '/* 😀 */ const step' + tag + attrs.indexOf(props) + ' = <' + tag + props + '/>;'))
].join("\r\n")
files.clear()
files.set(root + "/.smithers/workflows/data.tsx",source)
const matrix = await E.runPromise(Scan.scan(root).pipe(E.provideService(FS.FileSystem,fs), E.provide(P.layer)))
print("syntax", Report.toJson(Scan.toReport(matrix,"scan","fixed")))
