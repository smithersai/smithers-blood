// Executed after the actual pinned source by reference.py.
const ready = { protocolVersion: "2025-06-18", capabilities: { tools: {} } }
const tool = (name = "lookup", extra = {}) => ({ name, inputSchema: { type: "object" }, ...extra })
const one = { tools: [tool()] }
const done = { content: [{ type: "text", text: "ok" }] }
const encoded = value => new TextDecoder().decode(Rpc.encode(value))
const traces = []
async function capture(label, settings = {}) {
  const { mode = "catalog", selection = {}, args = {}, name = "lookup", options = {}, init = ready,
    pages = [one], result = done, error } = settings
  const config = { server: "demo", ...options }
  const remaining = [init, ...pages, result]
  const frames = [], packets = [], writes = []
  let id = 0
  fixture = {
    request: (method, params, timeout = config.requestTimeoutMs ?? 120000) => Effect.suspend(() => {
      id++
      frames.push(encoded({ jsonrpc: "2.0", id, method, params }))
      writes.push(timeout)
      const answer = method === "tools/call" && error ? {error} : {result: remaining.shift()}
      const packet = encoded({jsonrpc:"2.0", id, ...answer})
      packets.push(packet)
      const decoded = Rpc.classify(Rpc.parseFrame(packet)[0])
      if (decoded._tag === "Error") return Effect.fail(Transport.replyError(config.server, method, decoded))
      if (decoded._tag !== "Result") throw new Error("invalid fixture " + label)
      return Effect.succeed(decoded.result)
    }),
    notify: (method, params, timeout) => Effect.sync(() => {
      frames.push(encoded({ jsonrpc: "2.0", method, params }))
      writes.push(timeout)
    })
  }
  const work = Effect.gen(function* () {
    if (mode === "connected") return yield* McpFlows.connected({...config, ...selection})
    const client = yield* McpClient.connect(config)
    if (mode === "call") return yield* client.callTool(name, args)
    if (mode === "project") return McpFlows.mcp(client, selection)
    return client.tools
  })
  const outcome = await Effect.runPromise(Effect.scoped(Effect.result(work)))
  const expected = Result.isFailure(outcome)
    ? { code: outcome.failure.code, server: outcome.failure.server, message: outcome.failure.message }
    : outcome.success
  traces.push({label, mode, selection, name, args, config, frames, writes, packets, expected})
}

for (const version of McpClient.supportedProtocolVersions) {
  await capture(version, {init:{...ready,protocolVersion:version}})
}
for (const [index, init] of [null, {}, {...ready, protocolVersion: "unrecognized-version"}, {protocolVersion: ready.protocolVersion},
  {...ready,capabilities:[]}, {...ready,capabilities:{}}, {...ready, capabilities:{tools:null}}].entries()) {
  await capture("init " + index, {init})
}
for (const [index, page] of [null, {}, {tools:4}, {tools:[null]}, {tools:[{}]}, {tools:[tool("")]},
  {tools:[tool("a"),tool("a")]}, {tools:[tool("x",{inputSchema:null})]},
  {tools:[tool("x",{inputSchema:{type:["object"]}})]}, {tools:[tool("x",{outputSchema:null})]},
  {tools:[tool("x",{description:42})]}, {tools:[],nextCursor:null}, {tools:[],nextCursor:""}, {tools:[], nextCursor:1}].entries()) {
  await capture("page " + index, {pages:[page]})
}
const first = {tools:[tool("a",{description:"x\u0000\u202e\u2028\n\té"})], nextCursor: "page 🧭"}
const second = {tools:[tool("b"),tool("c")]}
await capture("paged",{pages:[first,second]})
await capture("cycle",{pages:[first,{tools:[],nextCursor:first.nextCursor}]})
await capture("duplicate across pages",{pages:[first,{tools:[tool("a")]}]})
await capture("pages full",{pages:[first,second],options:{maxCatalogPages:1}})
await capture("tools full",{pages:[first,second],options:{maxTools:2}})
for (const [limit,value] of Object.entries({maxToolNameBytes:3,maxToolDocumentBytes:16,maxCatalogDocumentBytes:16,
    maxCatalogPages:0,maxTools:0,handshakeTimeoutMs:0})) {
  await capture(limit,{options:{[limit]:value}})
}
for (const [index, word] of ["ok", "a b", "__proto__", "constructor", "a..b", "日本", "🧭", "é",
  "e\u0301", "\u0301x", "a\u00a0b", "\u200D", "a/b", "..", ".", "a ", "a  b", " x", "\u{1D159}", "\u{13440}",
  "\u{16FE4}", "\u{1BC9D}", "\u{e000}", "⠀", "\u{e0100}", "\u0001x", "\u2060x", "x\u2028", "x".repeat(129)].entries()) {
  await capture("name " + index,{pages:[{tools:[tool(word)]}]})
}
for (const [index, result] of [null, 2, {}, {content:{}}, {content:[1]}, {content:[],isError:1}, {content:[{}],structuredContent:null},
  {structuredContent:{}}, {structuredContent:{key:["a",true]}}, {content:[{type:"text",text:"failed"}],isError:true},
  {content:[],isError:false,structuredContent:{unsafe:"ordinary untrusted data"}}].entries()) {
  await capture("result " + index,{mode:"call",result})
}
await capture("unlisted",{mode:"call",name:"hidden tool"})
await capture("arguments",{mode:"call",args:["wrong"]})
await capture("call",{mode:"call",args:{query:"☕",page:2},options:{requestTimeoutMs:821,handshakeTimeoutMs:12}})
for (const [code,message] of [[-32601,"unknown TOOL secret"],[-32602,"Tool not found: secret"],[-32602,"unknown toolbox"],
  [-32602,"invalid params"],[-32001,"unrecognized tool"],[-32600,"remote secret"]]) {
  await capture("error " + traces.length,{mode:"call",error:{code,message,data:{secret:"hidden"}}})
}
const schema = {type:"object",required:["rows"],properties:{rows:{type:"array", items:{
  type:"object", required:["key","total"], properties:{key:{enum:[{a:1,b:[0]},false,null]},total:{type:["integer","null","ignored"]}}
}}}}
const pages = [{tools:[tool("lookup",{outputSchema:schema})]}]
const valid = {rows:[{key:{b:[0],a:1},total:1},{key:null,total:null}]}
for (const [index,result] of [{content:[]}, {content:[],isError:true}, {structuredContent:{},isError:true},
  {structuredContent:valid},{structuredContent:{}},{structuredContent:{rows:42}},{structuredContent:{rows:[{}]}},
  {structuredContent:{rows:[{key:1,total:0}]}},{structuredContent:{rows:[{key:false,total:1.2}]}}].entries()) {
  await capture("schema " + index,{mode:"call",pages,result})
}
const choices = [
  {}, {include:[]}, {include:["b","a"],exclude:["b"]}, {namePrefix:"local/tools"}, {namePrefix:""},
  {include:["absent"]}, {exclude:["absent"]}, {exclude:["b","b"]}
]
for (const mode of ["project","connected"]) {
  for (const [i,selection] of choices.entries()) await capture(mode + " " + i,{mode,pages:[first,second],selection})
}
// Test classification before session policy drops notifications, diagnostics
// and foreign ids. The Blood classification intentionally carries no raw
// request params, server diagnostic data or uncorrelated error text.
const messages = []
function classify(fields) {
  const input = JSON.parse(JSON.stringify({jsonrpc:"2.0", ...fields}))
  const {params, data, ...remaining} = Rpc.classify(input)
  const expected = remaining._tag === "UncorrelatedError" ? { _tag: remaining._tag } : remaining
  messages.push({input,expected})
}
for (const id of [undefined, null, 0, -1, 1.5, "0", "01", "-1", "", "雪", 9007199254740991, 9007199254740992,
                  "9007199254740991", "9007199254740992", [], {}, true]) {
  classify({id, result:null})
  classify({id, error:{code:-32601,message:"method",data:"withheld"}})
  classify({id, method:"ping", params:{}})
}
for (const extra of [{}, {method:4}, {method:"p",params:null}, {method:"p",params:[]},
  {method:"p",result:true}, {method:"p",error:null}, {result:null,error:{}}, {error:1}, {error:null},
  {error:{code:1.5,message:"why"}}, {error:{code:1,message:23}}, {error:{code:1}},
  {jsonrpc:2,result:{}}, {jsonrpc:"1.0",method:"ping"}]) classify({id:3,...extra})
console.log(JSON.stringify({traces,messages}))
