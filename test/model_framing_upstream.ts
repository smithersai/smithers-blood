// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const model = resolve("packages/smithers/agent/model")
const require = createRequire(join(model, "package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Stream: typeof import("effect/Stream") = await import(url("effect/Stream"))
const framing = await import(join(model, "src/Framing.ts"))
const binary = resolve(process.argv[2])
const seed = 80513
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 12
}
const strings = (out: Buffer) => out.length ? out.toString().trimEnd().split("\n").map(line => JSON.parse(line)) : []

async function compare(format: "sse" | "ndjson", raw: Buffer, size: number, must = false,
  limits: {maxRecordBytes?: number; maxResponseBytes?: number} = {}) {
  const pieces = Array.from({length: Math.ceil(raw.length / size)}, (_, index) => raw.subarray(index * size, (index + 1) * size))
  const factory = format === "sse" ? framing.makeSse : framing.makeNdjson
  const result = await Effect.runPromise(Effect.result(Stream.runCollect(factory(limits).frame(
    Stream.fromIterable(pieces), must,
  ))))
  const actual = Bun.spawnSync([binary, "model", "frames", format, "--chunk-bytes", String(size),
    ...(must ? ["--require-frame"] : []),
    ...(limits.maxRecordBytes === undefined ? [] : ["--record-bytes", String(limits.maxRecordBytes)]),
    ...(limits.maxResponseBytes === undefined ? [] : ["--response-bytes", String(limits.maxResponseBytes)]),
  ], {stdin: raw})
  if (result._tag === "Success") {
    assert.equal(actual.exitCode, 0, actual.stderr.toString())
    assert.deepEqual(strings(actual.stdout), Array.from(result.success), JSON.stringify({format, raw: [...raw], size}))
  } else {
    assert.equal(actual.exitCode, 1, actual.stdout.toString())
    assert.equal(actual.stderr.toString(), result.failure.code + "\n")
  }
}

const sse = Buffer.from("\uFEFF\uFEFF: note\r\nid: 1\rdata: one\r\ndata: 雪🚀\n\n" +
  "data\r\ndata:\r\n\r\nretry: 42\nevent: x\n\ndata: [DONE]\r\rdata: ignored\n\n")
const ndjson = Buffer.concat([Buffer.from("\uFEFF  {} \r\n\u2028\u00a0\n[\"雪🚀\"]\r\u0085\n"),
  Buffer.from([0x22, 0xE0, 0xA0, 0x41, 0xED, 0xA0, 0x80, 0xE2, 0x82])])
for (const size of [1, 2, 3, 4, 5, 8, 13, 65536]) {
  await compare("sse", sse, size, true)
  await compare("ndjson", ndjson, size)
  await compare("sse", Buffer.from("data: unfinished\r\n"), size, true)
  await compare("sse", Buffer.from("data: [DONE]\r\n\r\n"), size, true)
}
for (let test = 0; test < 100; test++) {
  const format = test % 2 ? "sse" : "ndjson"
  const parts = []
  const count = sample() % 10
  for (let index = 0; index < count; index++) {
    const term = ["\n", "\r\n", "\r"][sample() % 3]
    const body = JSON.stringify({id: index, text: ["雪", "🚀", "line\nnext", "\uFEFF", ""][sample() % 5]})
    parts.push(format === "sse" ? `: comment${term}data: ${body}${term}${term}` : body + term)
  }
  const finish = format === "sse" ? "data: no blank terminator\n" : "[false,\"last\"]"
  await compare(format, Buffer.from(parts.join("") + finish), 1 + sample() % 100, Boolean(count))
}
await compare("sse", Buffer.from("data: 42\n\n"), 32, true, {maxRecordBytes: 9, maxResponseBytes: 10})
await compare("sse", Buffer.from("data: 42\n\n"), 32, true, {maxRecordBytes: 8, maxResponseBytes: 10})
await compare("ndjson", Buffer.from("[]\r\n{}"), 32, false, {maxRecordBytes: 2, maxResponseBytes: 6})
await compare("ndjson", Buffer.from("[]\r\n{}"), 32, false, {maxRecordBytes: 2, maxResponseBytes: 5})
console.log(`Matched pinned Effect stream framing across 136 cases, seed ${seed}.`)
