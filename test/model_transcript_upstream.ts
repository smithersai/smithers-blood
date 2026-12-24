// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const model = resolve("packages/smithers/agent/model")
const require = createRequire(join(model, "package.json"))
const Schema = await import(pathToFileURL(require.resolve("effect/Schema")).href)
const { ModelEvent, settledMessage } = await import(join(model, "src/ModelEvent.ts"))
const decode = Schema.decodeUnknownSync(ModelEvent)
const binary = resolve(process.argv[2])
const seed = 80587
let state = seed
const sample = (range: number) => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 12) % range
}
const ids = ["", "text", "thinking", "call", "__proto__", "雪🚀"]
const text = ["", "雪", "🚀", "abc\n", "first", "last", "{\"unfinished\":"]
const stop = ["stop", "length", "tool-calls", "content-filter", "error", "aborted", "unknown"]

function native(events: ReadonlyArray<unknown>, valid = true) {
  const result = Bun.spawnSync([binary, "model", "transcript"], {
    stdin: Buffer.from(events.map(event => JSON.stringify(event)).join("\r\n")),
  })
  if (!valid) {
    assert.equal(result.exitCode, 1)
    assert.equal(result.stdout.toString(), "")
    assert.equal(result.stderr.toString(), "invalid_provider_output\n")
    return
  }
  assert.equal(result.exitCode, 0, result.stderr.toString())
  return JSON.parse(result.stdout.toString())
}

function check(events: ReadonlyArray<unknown>) {
  const expected = JSON.parse(JSON.stringify(settledMessage(events.map(decode))))
  assert.deepEqual(native(events), expected, JSON.stringify(events))
}

check([])
check([{type: "usage", costUsd: 0.001, inputTokens: 0},
  {type: "settle", stopReason: "tool-calls", responseId: "r", itemIds: [], timing: {attempts: 2, startedAt: 1,
    failedTries: [{failedMs: 25, code: "transport"}]}},
  {type: "text-delta", id: "x", text: "after"},
  {type: "usage", outputTokens: 42},
])
for (let pass = 0; pass < 96; pass++) {
  const events = []
  const count = sample(39)
  for (let index = 0; index < count; index++) {
    const id = ids[sample(ids.length)]
    const value = text[sample(text.length)]
    switch (sample(15)) {
      case 0: events.push({type: "text-start", id}); break
      case 1: events.push({type: "text-delta", id, text: value}); break
      case 2: events.push({type: "text-end", id}); break
      case 3: events.push({type: "thinking-start", id, ...(sample(2) ? {signature: value} : {})}); break
      case 4: events.push({type: "thinking-delta", id, text: value}); break
      case 5: events.push({type: "thinking-end", id}); break
      case 6: events.push({type: "tool-call-start", id, name: value}); break
      case 7: events.push({type: "tool-call-delta", id, arguments: value}); break
      case 8: events.push({type: "tool-call-end", id, ...(sample(2) ? {arguments: value} : {})}); break
      case 9: events.push({type: "tool-result", id, output: value, isError: Boolean(sample(2))}); break
      case 10: events.push({type: "usage", inputTokens: sample(666), cachedInputTokens: sample(32)}); break
      case 11: events.push({type: "usage", outputTokens: sample(70), reasoningTokens: sample(2)}); break
      case 12: events.push({type: "retry", attempt: index, code: "transport", delayMillis: sample(200)}); break
      default: events.push({type: "settle", stopReason: stop[sample(stop.length)], responseId: value,
        ...(sample(2) ? {itemIds: [value, id]} : {})})
    }
  }
  check(events)
}

for (const invalid of [{type: "future-event"}, {type: "text-delta", id: "x", text: []},
  {type: "usage", totalTokens: null}, {type: "tool-call-end", id: "x", arguments: null},
  {type: "settle", stopReason: "bad"}, {type: "settle", stopReason: "stop", itemIds: null},
  {type: "settle", stopReason: "stop", timing: {failedTries: [{failedMs: 0, code: "x", sentMs: null}]}}]) {
  assert.throws(() => decode(invalid))
  native([{type: "settle", stopReason: "stop"}, invalid], false)
}
console.log(`Matched 98 durable assistant-message folds and seven typed refusals with the pinned Effect model, seed ${seed}.`)
