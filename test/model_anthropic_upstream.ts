// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const model = resolve("packages/smithers/agent/model")
const require = createRequire(join(model, "package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Schema: typeof import("effect/Schema") = await import(url("effect/Schema"))
const { protocol } = await import(join(model, "src/AnthropicMessages.ts"))
const binary = resolve(process.argv[2])
// The local TLS integration test consumes this same fixture. Check its labels
// against Smithers without a network client, account or provider credentials.
const faults: Record<string, {status: number; body: unknown; code: string}> =
  await Bun.file(new URL("./model_anthropic_faults.json", import.meta.url)).json()
for (const [name, row] of Object.entries(faults)) {
  const actual = protocol.classifyError(row.status, JSON.stringify(row.body))
  assert.equal(actual.code, row.code, name)
}
const wire = (x: unknown) => JSON.parse(JSON.stringify(x))

const start = (index: number, content_block: unknown) => ({type: "content_block_start", index, content_block})
const delta = (index: number, delta: unknown) => ({type: "content_block_delta", index, delta})
const stop = (index: number) => ({type: "content_block_stop", index})
const terminal = {type: "message_stop"}
const reason = (stop_reason: string | null) => ({type: "message_delta", delta: {stop_reason}})
const partial = (index: number, partial_json: string) => delta(index, {type: "input_json_delta", partial_json})

let compared = 0
async function compare(events: ReadonlyArray<unknown>) {
  const sse = Buffer.from(events.map(value => `data: ${JSON.stringify(value)}\r\n\r\n`).join(""))
  const result = Bun.spawnSync([binary, "model", "anthropic"], {stdin: sse})
  const decoded = result.stdout.length ? result.stdout.toString().trimEnd().split("\n").map(line => JSON.parse(line)) : []
  const expected: unknown[] = []
  let state = protocol.stream.initial({})
  let error: string | undefined
  for (const event of events) {
    let value
    try {
      value = Schema.decodeUnknownSync(protocol.stream.event)(JSON.stringify(event))
    } catch {
      error = "invalid_provider_output"
      break
    }
    const next = await Effect.runPromise(Effect.result(protocol.stream.step(state, value)))
    if (next._tag === "Failure") {
      error = next.failure.code
      break
    }
    const [advanced, fresh] = next.success
    state = advanced
    expected.push(...fresh)
    if (protocol.stream.terminal(value)) break
  }
  if (error === undefined) expected.push(...(protocol.stream.onHalt?.(state) ?? []))
  assert.equal(result.exitCode, Number(error !== undefined), JSON.stringify({events, stdout: result.stdout.toString()}))
  assert.equal(result.stderr.toString(), error === undefined ? "" : error + "\n")
  assert.deepEqual(decoded, wire(expected), JSON.stringify(events))
  compared++
}

await compare([{type: "message_start", message: {id: "msg", usage: {input_tokens: 10,
  cache_creation_input_tokens: 2, cache_read_input_tokens: 3, output_tokens: 0, service_tier: "priority"}}},
start(0, {type: "thinking", thinking: "start", signature: ""}),
delta(0, {type: "thinking_delta", thinking: "🌱"}),
delta(0, {type: "signature_delta", signature: "left"}),
delta(0, {type: "signature_delta", signature: "right"}),
stop(0),
start(1, {type: "text", text: "hello"}), delta(1, {type: "text_delta", text: "!"}),
start(2, {type: "redacted_thinking", data: "sealed"}), stop(2),
start(3, {type: "tool_use", id: "call", name: "read", input: {}}),
partial(3, "{\"path\":"), partial(3, "\"fixture\"}"), stop(3),
{type: "message_delta", delta: {stop_reason: "tool_use"}, usage: {output_tokens: 11, service_tier: null}},
terminal, {type: "error", error: {type: "api_error", message: "after terminal"}}])
await compare([start(0, {type: "thinking", thinking: "unsigned"}), start(1, {type: "text", text: "tail"}),
  delta(0, {type: "thinking_delta", thinking: " still"}), start(2, {type: "tool_use", id: "lost", name: "fixture"}),
  partial(2, "{\"truncated\":"), {type: "ping"}])
await compare([start(0, {type: "tool_use", id: "invalid", name: "fixture"}), partial(0, "[]"), stop(0),
  reason("end_turn"), terminal])
await compare([start(0, {type: "tool_use", id: "truncated", name: "fixture"}), partial(0, "{\"x\":"), stop(0),
  reason("max_tokens"), terminal])
await compare([start(0, {type: "tool_use", id: "truncated", name: "fixture"}), partial(0, "{\"x\":"), stop(0),
  reason("refusal"), terminal])
await compare([start(0, {type: "tool_use", id: "extreme", name: "fixture"}), partial(0, "{\"x\":1e999}"),
  stop(0), reason("tool_use"), terminal])
await compare([start(0, {type: "tool_use", id: "empty", name: "fixture"}), stop(0), reason(null), terminal])
await compare([start(0, {type: "tool_use", name: "missing id"})])
await compare([{type: "message_start", message: {usage: {input_tokens: null}}}])
await compare([{type: "message_start", message: {usage: {input_tokens: 10, cache_read_input_tokens: 4}}},
  {type: "message_delta", usage: {input_tokens: null, cache_creation_input_tokens: 2, output_tokens: 7}},
  {type: "message_delta", usage: {cache_read_input_tokens: 0, input_tokens: 0}}, terminal])
await compare([{type: "message_delta", usage: {output_tokens: null}}])
for (const type of ["authentication_error", "overloaded_error", "api_error", "insufficient_quota", "unknown_event"]) {
  await compare([{type: "error", error: {type, message: "fixture"}}])
}
await compare([{type: "error", error: {type: "invalid_request_error", message: "maximum context length exceeded"}}])

// The same SSE envelope can instruct the caller to shrink the context,
// wait for funding, retry, or fix a malformed request. Read the expected
// outcome from the actual protocol, including any earlier delivered deltas.
for (const [type, message] of [
  ["invalid_request_error", "request (33012 tokens) exceeds the available context size (32768 tokens)"],
  ["exceed_context_size_error", "input refused"],
  ["invalid_request_error", "would exceed-the-context-window"],
  ["invalid_request_error", "EXCEEDS_AVAILABLE_CONTEXT_LENGTH"],
  ["invalid_request_error", "request exceeds the available message count"],
  ["rate_limit_error", "billingHardLimit"],
  ["overloaded_error", "creditBalance too low"],
  ["overloaded_error", "permissionDenied"],
  ["incorrectAPIKey", "request refused"],
  ["invalid_request_error", "usage\tlimit"],
  ["invalid_request_error", "cyberPolicy"],
  ["serviceUnavailable", "try again"],
  ["unknown_event", "api error"],
  ["unknown_event", "no-credits"],
  ["api_error", "quota exceeded"],
  ["api_error", "content was flagged"]
]) {
  await compare([start(0, { type: "text", text: "visible" }), { type: "error", error: { type, message } }, terminal])
}

const seed = 80641
let state = seed
const sample = (range: number) => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 12) % range
}
for (let trial = 0; trial < 70; trial++) {
  const events = [{type: "message_start", message: {id: `case-${trial}`, usage: {input_tokens: sample(50)}}}]
  const count = 1 + sample(6)
  const malformed = trial % 5 === 0
  for (let index = 0; index < count; index++) {
    const input = JSON.stringify({line: sample(600), words: ["雪", "🚀", null]})
    const points = Array.from(input)
    const midpoint = 1 + sample(points.length - 1)
    events.push(start(index, {type: "tool_use", id: `tool-${index}`, name: "fixture"}))
    events.push(partial(index, points.slice(0, midpoint).join("")))
    if (!malformed || index !== 0) events.push(partial(index, points.slice(midpoint).join("")))
    if (index % 2 === 0) events.push(stop(index))
  }
  if (trial % 7 !== 0) events.push(reason(trial % 3 ? "tool_use" : "max_tokens"), terminal)
  await compare(events)
}
console.log(`Matched ${compared} Anthropic event streams and ${Object.keys(faults).length} HTTP errors against the pinned Effect protocol, seed ${seed}.`)
