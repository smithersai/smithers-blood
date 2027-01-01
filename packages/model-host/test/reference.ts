// Offline differential only. The shell wrapper stages the pinned source and
// preinstalled dependencies in a new, disposable directory.
import { Effect, Layer, Schema, Stream } from "effect"
import { digestSync, WebCrypto } from "@smthrs/crypto"
import { Flow, FlowRuntime } from "@smthrs/flow"
import { Node } from "@smthrs/plan"
import { Model, ModelError, CanonicalJson } from "@smthrs/model"
import { AgentToolResult, AgentTurnJournal } from "@smthrs/rpc"
import { FlowEngine } from "./packages/smithers/flows/engine/src/index.ts"
import { runHostTurn } from "./packages/smithers/agent/model-host/src/HostTools.ts"
import { runModelTurn, providerRequest } from "./packages/smithers/agent/model-host/src/ModelTurnHost.ts"

const material = {
  routeId: "fixture", protocolId: "fixture", url: "offline:fixture", method: "POST", publicHeaders: {},
  body: [123, 125], bodyText: "{}"
}
const input = {
  runId: "r", instructions: "respond", messages: [
    { role: "user", content: "request" },
    { role: "assistant", content: "previous" },
    ...["a", "b"].map(call_id => ({ type: "function_call", name: "read", call_id, arguments: "{}" })),
    ...["a", "b"].map(call_id => ({ type: "function_call_output", call_id, output: "done" }))
  ],
}
const request = providerRequest(input, { modelId: "fixture", maxTokens: 32 })
const route = { prepare: () => Effect.succeed({ ...material, body: new Uint8Array(material.body) }) }
const settle = (stopReason = "stop") => ({ type: "settle", stopReason })
const text = { type: "text-delta", id: "x", text: "hello 🦊\n" }
const usage = { type: "usage", inputTokens: 2.5, outputTokens: 4, reasoningTokens: 8 }
const retry = { type: "retry", code: "transport", attempt: 1, delayMillis: 0 }
const tool = [
  { type: "tool-call-start", id: "t", name: "read" },
  { type: "tool-call-delta", id: "t", arguments: "{\"n\":" },
  { type: "tool-call-delta", id: "t", arguments: "2}" },
  { type: "tool-call-end", id: "t" }
]
const cases: { events: any[], host?: boolean, fault?: string }[] = [
  { events: [text, { ...text, type: "thinking-delta" }, { ...text, text: "" }, settle()] },
  { events: [usage, settle(), { type: "usage", outputTokens: 0, cachedInputTokens: 0.6, inputTokens: -5 }] },
  { events: [usage, ...tool, settle("tool-calls")] },
  { events: [usage, ...tool, settle("tool-calls")], host: true },
  { events: [usage, ...tool.slice(0,3), { ...tool[3], arguments: "{}" }, settle("tool-calls")] },
  { events: [usage, ...tool, retry, text, settle()], host: true },
  { events: [text, usage, retry, text, settle()] },
  { events: [text] },
  { events: [settle(), settle()] },
  { events: [tool[1]] },
  { events: [tool[3]] },
  { events: [settle(), retry] },
  { events: [], fault: "invalid_provider_output" },
  { events: [{ type: "text-start", id: "x" }], fault: "transport" },
  { events: [text], fault: "transport" },
  ...["stop", "length", "tool-calls", "aborted", "error", "content-filter", "unknown"].map(reason =>
    ({ events: [usage, settle(reason)], host: true })),
  ...["authentication","quota_exceeded","rate_limited","transport","provider_internal","call_timeout"].map(fault =>
    ({ events: [usage], fault }))
]
const outputs = []
for (const [index, test] of cases.entries()) {
  const frames: unknown[] = []
  const attempts: string[] = []
  const provider = (events: any[], fault?: string) => Model.make({
    stream: (req) => {
      attempts.push(req.modelId + "/" + (req.params.maxTokens ?? "-"))
      const ok = Stream.fromIterable(events)
      return fault ? Stream.concat(ok, Stream.fail(new ModelError.ModelError({code:fault,message:"fixture"}))) : ok
    }
  })
  const program = Effect.gen(function*(){
    const runtime = yield* FlowRuntime.FlowRuntime
    const flow = Flow.make("test", {payload:{}, success:Schema.Unknown,error:Schema.Unknown,body:()=>Node.succeed(undefined)})
    const options = { modelId: "fixture", route, maxTokens: 32, fallbacks: [{
      model: provider([text, settle()]), route, modelId: "other", outputTokenLimitSupported: false
    }] }
    yield* runtime.register(flow, () => runModelTurn(
      provider(test.events, test.fault), input, options,
      f => Effect.sync(() => { frames.push(f) }),
      test.host ? { usage:{ inputTokens: 4, cachedInputTokens: 2 } } : undefined
    ).pipe(Effect.match({onFailure: e => ({ failure:e.code }), onSuccess: held => ({ held })})))
    return yield* runtime.execute(flow,{executionId:"x"+index,payload:{}})
  })
  const result = await Effect.runPromise(program.pipe(
    Effect.provide(Layer.merge(FlowEngine.layerMemory,WebCrypto.layer)), Effect.scoped
  ))
  const row = {attempts,frames,...result}
  if (process.argv.includes("--rows")) console.log(index, JSON.stringify(row))
  outputs.push(row)
}
if (process.argv.includes("--rows")) console.log(JSON.stringify(request))
const key = digestSync(CanonicalJson.stringify({request: JSON.parse(JSON.stringify(request)), prepared: material}))
const initial = {version:1,runId:"r",legId:"leg",batch:0,position:0,hash:"0".repeat(64)}
let expected = initial
const bodies = []
for (const frame of outputs[0].frames) {
  bodies.push(JSON.stringify({turnId:"turn",generation:1,expected,frames:[frame]}))
  const hash = digestSync(AgentTurnJournal.agentTurnJournalDigestInput("batch", {
    version:1, runId:"r", legId:"leg",batch:expected.batch+1,from:expected.position+1,previousHash:expected.hash,frames:[frame]
  }))
  expected = {...expected,batch:expected.batch+1,position:expected.position+1,hash}
}
console.log(key)
console.log(digestSync(CanonicalJson.stringify(JSON.parse(JSON.stringify(outputs)))))
console.log(digestSync(bodies.join("\n")))
console.log(expected.hash)

// The actual host loop, offered no commands or transports. Its response to
// "read" is the deterministic unknown-tool result. Nothing is executed.
const transcripts = []
for (const limit of [2, AgentToolResult.MAX_TOOL_LEGS]) {
  const frames = []
  const requests = []
  const script = Model.make({
    stream: req => {
      requests.push(req.messages)
      return Stream.fromIterable(requests.length <= limit
        ? [usage, ...tool, settle("tool-calls")] : [usage, text, settle()])
    }
  })
  const program = Effect.gen(function*() {
    const runtime = yield* FlowRuntime.FlowRuntime
    const flow = Flow.make("loop", {payload:{}, success:Schema.Unknown,error:Schema.Unknown,body:()=>Node.succeed(undefined)})
    yield* runtime.register(flow, () => runHostTurn(
      script, {request: input}, {modelId: "fixture", route, maxTokens:32},
      frame => Effect.sync(() => { frames.push(frame) }), {}
    ))
    return yield* runtime.execute(flow,{executionId:"loop"+limit,payload:{}})
  })
  await Effect.runPromise(program.pipe(Effect.provide(Layer.merge(FlowEngine.layerMemory,WebCrypto.layer)), Effect.scoped))
  if (process.argv.includes("--rows")) console.log(JSON.stringify([frames, requests.length]))
  transcripts.push({frames, requests})
}
console.log(digestSync(CanonicalJson.stringify(JSON.parse(JSON.stringify(transcripts)))))
const bounded = ["", "a\nb\n", "\ufeff🦊".repeat(3000), "line\n".repeat(1000)].flatMap(text =>
  [0, 1, 35, 60, 16384].map(bytes => AgentToolResult.boundToolResult(text, bytes)))
console.log(digestSync(CanonicalJson.stringify(bounded)))
const numeric = { ...request, tools:[{name:"shape",description:"map",parameters:JSON.parse(
  '{"10":10,"2":2,"01":{"1":1,"0":0},"__proto__":true,"🦊":42,"4294967295":9,"4294967294":8}'
)}] }
console.log(digestSync(CanonicalJson.stringify({request: JSON.parse(JSON.stringify(numeric)), prepared: material})))
