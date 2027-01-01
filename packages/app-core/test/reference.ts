import { deepStrictEqual as equal } from "node:assert"
import * as Fixture from "./packages/smithers/app-core/test/support/fixture.ts"
import { CauseReceipt } from "./packages/smithers/app-core/src/index.ts"

// Drive each client using its own adapter. All operations and fixture
// credentials are local values supplied by the original synthetic fixture.
const { run } = Fixture
const string = { type: "string" } as const
const flags = {
  type: "object", additionalProperties: false,
  properties: {
    format: string, outFormat: string, inputJson: string, fooBar: string, foo_bar: string,
    "arg.f": string, n: {type:"number"}, yes: {type:"boolean"}, doc: {type:"object"}
  }
}
const additions = [
  {
    tag:"table/export", title:"Export a table",
    payload: {
      type:"object", properties:{format:{type:"string",enum:["csv","tsv"]},table:{type:"string",minLength:1}},
      required:["format","table"], additionalProperties:false
    },
    run: (payload,tx) => { tx.put("exports",payload.table,payload); return payload }
  },
  { tag:"edge/flags", title:"Flags", payload:flags, run:payload => payload },
  { tag:"edge__flags", title:"Collision", payload:{type:"object"}, run:payload => payload },
  { tag:"numbers", title:"Numbers", payload:{type:"object",properties:{count:{type:"integer",minimum:1}}}, run:payload => payload }
]
const trace = [
  {tag:"plan/upsert-node",payload:{page:"roadmap",blockId:"b1",title:"Draft"}},
  {tag:"workflow/start",payload:{page:"roadmap",blockId:"b1"}},
  {tag:"plan/upsert-node",payload:{page:"roadmap",blockId:"b1",title:"Revised"}},
  {tag:"workflow/start",payload:{page:"roadmap",blockId:"b1"}},
  {tag:"pane/maximize",payload:{paneId:"out/run-4"}},
  {tag:"ref/cause",payload:{ref:"out/run-2"}},
  {tag:"ref/cause",payload:{ref:"out/run-4"}},
  {tag:"plan/nodes",payload:{}},
  {tag:"table/export",payload:{format:"csv",table:"list"}},
  {tag:"plan/upsert-node",payload:{page:"世界",blockId:"π",title:"🛶\nB"}},
  {tag:"workflow/start",payload:{blockId:"π",page:"世界"}},
  {tag:"plan/nodes",payload:{key:"世界#π"}},
  {tag:"workflow/runs",payload:{}}
]
const rpc = (method, params?, id:unknown = "id") => JSON.stringify({jsonrpc:"2.0",id,method,params})
const tool = (name,args) => rpc("tools/call",{name,arguments:args})
const wires = [
  "{", "[]", "{}", '{"jsonrpc":"2.0","method":"ping"}',
  '{"jsonrpc":"2.0","method":"tools/call","params":{"name":"pane__maximize","arguments":{"paneId":"silent"}}}',
  rpc("initialize"), rpc("ping", {}, 42), rpc("ping", {}, null), rpc("ping",{},1.5),
  ...["1e2","1.00","-0","9007199254740993","1.2e-3"].map(n=>'{"jsonrpc":"2.0","method":"ping","id":'+n+'}'),
  ...["1e2","1.00","-0","9007199254740993","1.2e-3"].map(n=>'{"jsonrpc":"2.0","method":"tools/call","id":"n","params":{"name":"numbers","arguments":{"count":'+n+'}}}'),
  '{"jsonrpc":"2.0","method":"tools/call","id":7,"params":{"name":"numbers","arguments":{"count":2,"data":{"z":"last","11":1e3,"2":1.0,"03":3}}}}',
  rpc("tools/list"), rpc("other"), rpc("tools/call",null), tool("nonesuch",{}),
  tool("edge__flags",{}), tool("run__answer",{}), tool("pr__merge",{number:1}),
  tool("ref__cause",{ref:"out/run-2"}), tool("ref__cause",{ref:"missing"}),
  tool("plan__upsert-node",{}), tool("plan__nodes",{unknown:true}), tool("workflow__start",{page:"missing",blockId:"x"}),
  tool("pane__maximize",{paneId:"ok"}), tool("plan__nodes",{key:"roadmap#b1"}),
]
const argv = [
  [], ["--missing"], ["absent","--unexpected"], ["ref/cause","--ref"], ["ref/cause","--ref","out/run-2"],
  ["run/answer","--run-id","a","--value","b"], ["pr/merge","--number","3"],
  ["table/export","--format","csv"], ["table/export","--arg.format","csv","--table","output"],
  ["table/export","--input-json",'{"format":"tsv"}',"--table","other","--out-format","md"],
  ["table/export","--table","a","--arg.table","b"], ["table/export","--input-json","[]"],
  ["table/export","--input-json",'{"table":"a"}',"--table","b"], ["table/export","--input-json","{}","--input-json","{}"],
  ["edge/flags","--foo-bar","a"], ["edge/flags","--arg.fooBar","a","--arg.foo_bar","b","--arg.arg.f","ok"],
  ["edge/flags","--arg.inputJson","raw","--arg.outFormat","x","--n","-1.25","--yes","true","--doc",'{"x":[]}' ],
  ["edge/flags","--yes","yes"], ["edge/flags","--doc","["], ["edge/flags","--format","html"],
  ["edge/flags","--out-format","raw"], ["edge/flags","--n",""], ["edge/flags","--n","1e999"],
  ["workflow/start","--page","missing","--block-id","x"], ["plan/nodes","--format","md"],
  ["numbers","--input-json",'{"count":2,"data":{"z":"last","11":1e3,"2":1.0,"03":3}}',"--format","md"],
  ...["3","-3","2.5","0x10","0o12","0b10","1e2","NaN"," ","01","123abc","+4","1.",".5","0Xf","\u00a0+3\u00a0","\ufeff3","\t1\n","-0","+0","0x","--3","1e-309","0b11","0o7","0x10000000000000800","0x10000000000000801","0X"+"f".repeat(256),"1_2","0x+1","\u00851"].map(n=>["numbers","--count",n])
]
const plain = x => JSON.parse(JSON.stringify(x))
let first
for (const label of ["CLI","MCP","SDK","GUI"]) {
  const { engine } = await Fixture.world()
  const { mcp, cli, gui, sdk, all } = await Fixture.clients(engine)
  for (const flow of additions) await run(engine.register(flow))
  const client = all.find(c => c.label === label)!
  const steps = []
  for (const item of trace) {
    const outcome = await client.call(item.tag,item.payload)
    if (!outcome.ok) throw new Error(label+" "+item.tag+" refused "+outcome.code)
    steps.push(outcome.value)
  }
  const snapshot = engine.snapshot()
  if (!first) first = snapshot
  equal(snapshot, first)
  const payload = { client:label, flows:Fixture.flows, projections:Fixture.projections, additions, trace, wires, argv }
  const result = Bun.spawnSync([process.argv[2]], {
    stdin:Buffer.from(JSON.stringify(payload)), stdout:"pipe", stderr:"pipe"
  })
  if (result.exitCode !== 0) throw new Error(label+" "+result.stderr.toString())
  const blood = JSON.parse(result.stdout.toString())
  for (const [index,value] of steps.entries()) equal(blood.trace[index],plain(value))
  equal(blood.trace.length,steps.length)
  equal(blood.snapshot,snapshot)
  equal(blood.commands,plain(await run(cli.cli.commands)))
  equal(blood.skill,await run(cli.cli.skill))
  equal(blood.sdk,plain(await run(sdk.sdk.catalog)))
  equal(blood.actions,plain(await run(gui.gui.actions.list)))
  equal(blood.strip,plain(await run(gui.gui.hostStrip.items)))
  equal(blood.palette,plain(await run(gui.gui.palette)))
  for (const [i,wire] of wires.entries()) {
    const expected = await run(mcp.server.handle(wire)) ?? null
    if (expected !== blood.replies[i]) console.error("RPC discrepancy",i)
    equal(blood.replies[i],expected)
  }
  for (const [i,args] of argv.entries()) {
    const expected = await run(cli.cli.run(args))
    if (expected.stdout !== blood.exits[i].stdout || expected.stderr !== blood.exits[i].stderr) console.error("CLI discrepancy",args)
    equal(blood.exits[i],expected)
  }
  equal(blood.pressed,plain(await run(gui.gui.hostStrip.press("pr/merge",{number:4},{confirmed:true}))))
  console.log(label,trace.length,"steps,",wires.length,"RPC wires,",argv.length,"exits,",await run(CauseReceipt.sha256(snapshot)))
}
