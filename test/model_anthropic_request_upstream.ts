// Compare against the pinned Smithers protocol and its installed Effect version.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const model = resolve("packages/smithers/agent/model")
const require = createRequire(join(model, "package.json"))
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Schema: typeof import("effect/Schema") = await import(pathToFileURL(require.resolve("effect/Schema")).href)
const { protocol } = await import(join(model, "src/AnthropicMessages.ts"))
const { ModelRequest } = await import(join(model, "src/ModelRequest.ts"))
const binary = resolve(process.argv[2])

const text = (value: string) => ({ type: "text", text: value })
const user = (value: string) => ({ role: "user", content: [text(value)] })
const assistant = (content: unknown[], stopReason = "stop") => ({ role: "assistant", content, stopReason })
const call = (id: string, name: string, args = "{}") => ({ type: "tool-call", id, name, arguments: args })
const tool = (toolCallId: string, output: string, names: string[] = []) => ({ role: "tool", content: [
  { type: "tool-result", toolCallId, content: output, addedToolNames: names },
] })
const decl = (name: string, deferred = false, loader = false) => ({ name, description: `Call ${name}`,
  parameters: { type: "object", properties: { path: { type: "string" } } }, deferred, loader })
const base = { modelId: "claude-opus-4-6", system: [text("setup 1"), text("setup 2")], messages: [user("hello 𐐀")],
  tools: [], params: {} }

let count = 0
async function compare(params: object, native = false) {
  const request = { ...base, ...params }
  const input = Buffer.from(JSON.stringify(request))
  const actual = Bun.spawnSync([binary, "model", "anthropic-request", ...(native ? ["--native-deferred"] : [])], { stdin: input })
  const parsed = Schema.decodeUnknownOption(ModelRequest)(request)
  const result = parsed._tag === "Some" ? await Effect.runPromise(Effect.result(protocol.body.from(parsed.value, { native }))) : undefined
  const success = result?._tag === "Success"
  assert.equal(actual.exitCode, Number(!success), JSON.stringify({ request, native, output: actual.stderr.toString() }))
  if (success) {
    assert.equal(actual.stderr.toString(), "")
    assert.deepEqual(JSON.parse(actual.stdout.toString()), JSON.parse(JSON.stringify(result.success)), JSON.stringify({request, native}))
  } else {
    assert.equal(actual.stdout.toString(), "")
    assert.equal(actual.stderr.toString(), "invalid_request\n")
  }
  count++
}

await compare({})
await compare({ messages: [assistant([text("bad first role")])] })
await compare({ params: { temperature: null } })
await compare({ tools: [{ ...decl("bad"), parameters: [] }] })
await compare({ modelId: "claude-opus-5-2-20261201", params: { thinkingBudget: 100 } })
await compare({ messages: [user("start"), assistant([call("a", "x")]), tool("a", "result")] })

const families = ["claude-opus-5-2-20261201", "claude-haiku-5-5", "claude-opus-4-7", "claude-sonnet-4-6",
  "claude-opus-4-5-20251101", "CLAUDE-MYTHOS-5-1-10", "claude-fable-5-1", "claude-sonnet-4-6-20260201",
  "claude-mythos-preview", "unknown-local", "claude-sonnet-5-123", "claude-fable-5-1-", "claude-haiku-4-5"]
const efforts = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
const reasons = ["stop", "length", "tool-calls", "content-filter", "error", "aborted"]
const catalog = [decl("Loader", false, true), decl("lookup", true), decl("WRITE", true), decl("wRiTe"), decl("default")]
let seed = 81013
const pick = (limit: number) => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return Math.floor(seed * limit / 4294967296)
}
for (let index = 0; index < 146; index++) {
  const modelId = families[pick(families.length)]!
  const messages: unknown[] = [user(pick(3) ? "begin" : "")]
  const reason = reasons[pick(reasons.length)]!
  const signature = pick(2) ? "signed🚀" : "redacted:opaque-body"
  const selected = pick(2) ? "lookup" : "Loader"
  messages.push(assistant([text(""), {type: "thinking", text: "unsigned"}, {type: "thinking", text: "kept", signature},
    call("overlap", selected, pick(4) ? '{"name":"雪","num":1.25}' : "{incomplete")], reason))
  messages.push(tool("overlap", "untrusted tool output https://fixture.test", [" Lookup ", "WRITE", "LOOKUP", "unknown"]))
  if (pick(2)) messages.push(assistant([call("overlap", "lookup")], "tool-calls"), tool("overlap", "output 2", ["LOOKUP"]))
  messages.push(user("dynamic text"))
  const params = [
    {}, { reasoningEffort: efforts[pick(efforts.length)] }, { temperature: 0.4, topP: 1, topK: 4 }, { thinkingBudget: 6000 },
    { maxTokens: 2000, thinkingBudget: 2000 }, { maxTokens: 513, stopSequences: ["\nend"] },
    { stopSequences: [] }, { maxTokens: 128000, reasoningEffort: "xhigh", thinkingBudget: 1234 },
  ][pick(8)]
  await compare({ modelId, messages, params, tools: pick(4) ? catalog : catalog.slice(1, 4),
    system: pick(2) ? [text("system")] : [], cacheBoundary: pick(messages.length + 2),
    ...(pick(5) === 0 ? { toolChoice: "none" } : {}), cacheKey: "ignored", serverTools: [{type: "web_search"}] }, pick(2) === 0)
}

console.log(`Matched ${count} native request results against the pinned Smithers Effect protocol.`)
