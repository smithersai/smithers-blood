// Exercise the pinned package macros with recording target constructors.
import {file,glob} from "./ports.ts"
import {mkdirSync,writeFileSync} from "node:fs"
import {join} from "node:path"
import {createHash} from "node:crypto"
const T = await import("./packages/repo-targets/src/index.ts")
const G = await import("./packages/repo-targets/scripts/circular.mjs")
const {default:cycles} = await import("madge/lib/cyclic.js")
function hash(name:string, data: unknown) {
  const raw=JSON.stringify(data)
  console.log(name,createHash("sha256").update(raw).digest("hex"),Buffer.byteLength(raw))
}
const cwd="packages/a"
const label=(key:string)=>"//"+cwd+":"+key
function plan(options:any, deps:string[]=[]) {
  const {testParts,...targets} = T.BuildAndCheckTypeScriptPackage({cwd,...options}).provide(...deps as any)
  const parts=Object.entries(testParts).map(([key,value])=>["testParts."+key,value] as const)
  const slots=[["lib",targets.lib],["check",targets.check],...parts,...Object.entries(targets).slice(2)]
  const names=new Map(slots.map(([key,value])=>[value,label(String(key))]))
  const ref=(v:unknown)=>names.get(v)??v
  return {cwd,declarations:slots.map(([key,v]:any)=>{
    const {rule,attrs,dependencies}=v
    const {cwd,...rest}=attrs
    // The graph spells the suite's test identities as labels. Attribute
    // order is normalized by moving cwd to the end for every constructor.
    if(rule==="Suite") {
      const tests=rest.tests.map(ref)
      return {key,rule,attrs:{tests,exclusive:rest.exclusive},dependencies:tests}
    }
    return {key,rule,attrs:{...rest,cwd},dependencies:dependencies.map(ref)}
  })}
}
const common={
  reads:["//lib:sources"],testTimeoutMs:55,testTools:[{_tag:"HostBin",name:"git"}],testEnv:{CI:"1"},
  testData:["fixtures/**",file("a.txt")],testUnits:"file",testHosts:["darwin"],
  checkDeps:["//app:types"],testDeps:["//app:fixtures"],benchDeps:["//app:benchData"],
  benchData:["bench/*.json"],benchEnv:{A:"b"},benchCache:false,
  buildInputs:[file("tools/build.sh")],buildExtraDirs:["generated"],
  examples:[{page:file("p"),example:file("a"),test:file("t")}],
}
const parts={
  smoke:{config:file("smoke.ts"),tests:glob("test/smoke/**"),testSources:[],testData:[],reads:[],deps:[],tools:[],units:"target"},
  full:{config:file("full.ts"),timeoutMs:1000,extraSources:[file("large.txt")]},
}
const pm={name:"pnpm",version:"11.25.0",executable:"pnpm",runtime:{name:"node",version:">=26.4.0",executable:"node"}}
writeFileSync("pnpm-workspace.yaml", "packages: [none/*]")
const plans=[
  plan({}),
  plan({...common,testParts:parts,benchHosts:["linux"],benchTimeoutMs:70,benchEnvironment:"jsdom"},["//tools:lib"]),
  plan({...common,testParts:parts,testProgram:file("test.mjs"),packageManager:pm,benchProgram:file("bench.mjs"),
    benchArgs:["--all"],vitestConfig:null,circularScript:file("custom.mjs")},["//tools:lib"]),
  plan({testProgram:file("tests.cjs"),benchProgram:file("bench.ts"),testTsconfig:file("other.json")}),
]
plans.forEach((row,i)=>hash("build"+i,row))

const root=join(process.cwd(),"membership")
const setups:any[]=[
  ["packages/unlisted","a",{dependencies:{c:"*"}}],["packages/a/node_modules/dep","a",{}],
  ["packages/a","a",{dependencies:{b:"*"},devDependencies:{c:"*",dev:"*"}}],
  ["packages/a-b","b",{peerDependencies:{p:"*"},devDependencies:{ignored:"*"},
    exports:{".":"./dist/index.js","./public":["./extra.ts",{"x":"./misc/*.ts"},null,"./absent"]}},["extra.ts","misc/nested.ts","jsconfig.json"]],
  ["packages/a/b","c",{optionalDependencies:{a:"*",opt:"*"}},["bin/run"]],
  ["packages/a-b-2","dev",{dependencies:{outside:"*"}}],
  ["packages/ignored","ignored",{}],["packages/opt","opt",{}],["packages/peer","p",{}],
  ["packages/test","t",{dependencies:{p:"*",other:"*"}}],["packages/z","other",{}],
]
for(const [dir,name,manifest,paths=[]] of setups.sort(([a],[b])=>a<b?-1:1)) {
  for(const path of ["package.json","src/a.ts",...paths]){
    const target=join(root,dir,path)
    mkdirSync(join(target,".."),{recursive:true})
    writeFileSync(target, JSON.stringify({name,...manifest}))
  }
}
writeFileSync(join(root,"pnpm-workspace.yaml"),"packages: [packages/*, packages/a/*, packages/a/b, packages/a/node_modules/*, '!packages/unlisted']")
const groups = (entries:any)=>Object.entries(entries).map(([key,x]:any)=>({key,cwd:x.attrs.cwd,srcs:x.attrs.srcs}))
hash("workspace",[groups(T.WorkspaceSources({root,cwd})),groups(T.TestSources({root,cwd,imports:["t"]})),
  groups(T.WorkspaceSources({root,cwd,files:["test/**","src/a.ts","missing.ts","{js,ts}config.json"]}))])

const declared = (key:string,x:any)=>({key,rule:x.rule,attrs:x.attrs,dependencies:x.dependencies})
const reviewCases=[
  {cwd}, {cwd:".",summary:"public",base:"base/main",featured:true,model:"offline"},
  {cwd,engine:"claude",model:"fixture",include:[file("src/index.ts"),glob("src/**",{exclude:["src/gen/**","//old/**"],allowEmpty:true})],
    context:[file("//shared/readme.md"),file("../README.md")],deps:["//docs:prepare"]},
]
const reviews = reviewCases.flatMap((o:any)=>[
  declared("reviewDocs",T.ReviewDocsAgainstCode(o)),
  declared("reviewJsdoc",T.ReviewJsdocAgainstCode(o)),
  declared("reviewTagsMigrationsAndKeys",T.ReviewTagsMigrationsAndKeys(o)),
])
hash("reviews",reviews)

for(const role of ["library","app-library","host","components"] as const){
  const options={cwd,role}
  const rows = [T.SdkRules(options),T.SdkRules({...options,tests:["src/**/*.test.tsx"],knownDeepImports:{packages:["@smthrs/cli","@smthrs/bridge-1"],because:"staged"}})]
  hash("sdk-"+role,rows.map(x=>[declared("importRules",x.importRules),declared("jevRules",x.jevRules)]))
}
const cyclic:unknown[] = []
for(let seed=0;seed<83;seed++) {
  const graph:Record<string,string[]>={}
  const n=seed%19+1
  for(let i=0;i<n;i++) {
    const deps:string[]=[]
    for(let j=0;j<n;j++) if((seed+i*11+j*3+i*j*7)%13<3) deps.push("m"+j+".ts")
    graph["m"+i+".ts"]=deps
  }
  const paths=cycles(graph)
  cyclic.push([paths,G.report(paths)??null])
}
hash("cycles",cyclic)
import {matchesGlob} from "node:path"
const globs=["src/**","src/**/!(*.test).ts","src/**/*.{ts,tsx,js}","@smthrs/!(known|legacy)","@smthrs/*",
  "*","**","**/*","**/*.ts","**/apps/**","/src/**","node:*","./*","../**","test/**/*.test.???","*.ts"]
const names=["src","src/a.ts","src/a.test.ts","src/a.test.tsx","src/sub/nested.js","src/dir/a.ts","src/.a.ts",".index.ts",
  "@smthrs/cli","@smthrs/known","@smthrs/legacy","node:url","fs/promises","a","/apps/x","a/apps/x","x.ts","./x.ts","../y.ts",
  "test/a.test.ts","test/x/a.test.tsx","/src/path/t"]
hash("glob",globs.flatMap(p=>names.map(s=>matchesGlob(s,p))))
