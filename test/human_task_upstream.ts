// Run from the pinned Smithers source workspace with Effect 4.1.1 installed.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { resolve } from "node:path"

const requirePinned = createRequire(resolve("package.json"))
const { validate, validateSchema } = await import(requirePinned.resolve("@smthrs/flow/HumanTask"))
const binary = resolve(process.argv[2])
const seed = 77143
let state = seed
let count = 0

function pick(max: number): number {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 8) % max
}

function compare(operation: "validate" | "validate-schema", raw: string): void {
  const input = JSON.parse(raw)
  const complaint = operation === "validate" ? validate(input.value, input.request) : validateSchema(input)
  const result = Bun.spawnSync([binary, "human-task", operation, "--json"], { stdin: Buffer.from(raw) })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.deepEqual(JSON.parse(result.stdout.toString()),
    complaint === undefined ? { accepted: true } : { accepted: false, complaint },
    JSON.stringify({ seed, count, input }).slice(0, 1600))
  count++
}

function answer(value: unknown, request: Record<string, unknown>): void {
  compare("validate", JSON.stringify({ request, value }))
}

let values: Array<unknown> = [
  null, false, true, "", "canary", "stable", "🚢", "a".repeat(600), "🚢".repeat(311),
  "\"\\\t\n\u0000", 0, -1, 1.5, 5e-324, 1e-7, 1e21, 10.125, 1e308,
  ["canary", "stable"], ["stable", "canary"], ["stable", "stable"], ["canary", null],
  { x: 1, y: [2, "", true] }, JSON.parse('{"__proto__":1, "toString": null}'),
  {"00": 4, "1": [3], "10": 1, "3": [5], snow: "雪", long: "x".repeat(2100)},
]
const requests: Array<Record<string, unknown>> = [
  { kind: "ask" }, { kind: "confirm" }, { kind: "select" }, { kind: "rank" },
  { kind: "select", options: ["canary", "stable"] }, { kind: "rank", options: ["canary", "stable"] },
  { kind: "rank", options: ["stable", "stable"] }, { kind: "rank", options: ["canary", 3] },
  { kind: "select", options: ["🚢".repeat(140), "a".repeat(480)] },
  { kind: "select", options: ["A".repeat(4095)] }, { kind: "json" },
  { kind: "json", schema: { type: "integer" } },
  { kind: "json", schema: { type: "number", nullable: true, enum: [1, 0, null] } },
  { kind: "json", schema: { items: { enum: ["stable", null] } } },
  { kind: "json", schema: { enum: [{ y: [2.0, "", true], x: 1.0 }] } },
  { kind: "json", schema: { required: ["toString"] } },
  { kind: "json", schema: { properties: { x: { type: "null" }, y: { items: { type: "string" } } } } },
  { kind: "json", schema: { type: "object", additionalProperties: false } },
  { kind: "json", schema: { items: { nullable: 1 }, required: [0] } },
]
for (const value of values) for (const request of requests) answer(value, request)

const leafSchemas: Array<Record<string, unknown>> = [
  {}, { type: "boolean" }, { type: "integer" }, { type: "number" }, { type: "string", nullable: true },
  { enum: [false, 1, { y: 2, x: [1, null] }] }, { description: 3 }, { type: "undefined" },
  { required: ["foo", "toString"] }, { required: ["foo", "foo"] }, { required: null },
  { enum: null }, { enum: [] }, { uniqueItems: false }
]
for (let trial = 0; trial < 160; trial++) {
  const schema = leafSchemas[pick(leafSchemas.length)]
  const condition = {
    type: "object",
    properties: { foo: { items: schema }, toString: leafSchemas[pick(leafSchemas.length)] },
    required: pick(2) ? ["foo"] : []
  }
  const input = { foo: [values[pick(values.length)], values[pick(values.length)]] }
  answer(input, { kind: "json", schema: condition })
  compare("validate-schema", JSON.stringify(condition))
}
for (const raw of [
  '{"request":{"kind":"select","options":["a"]},"value":{"3":42,"z":false,"2":1,"z":true,"1":1e3}}',
  '{"request":{"kind":"json","schema":{"type":"number"}},"value":1e999}',
  '{"request":{"kind":"json","schema":{"properties":{"10":{"type":"integer"},"2":{"type":"null"}}}},"value":{"10":false,"2":false}}',
]) compare("validate", raw)

const long = "x".repeat(131070)
for (const value of [long, long + "x", ["x".repeat(131070), long], "🐙".repeat(32768), Array(10000).fill(false),
  Object.fromEntries(Array.from({ length: 10000 }, (_, i) => [String(i), false]))]) {
  answer(value, { kind: "json" })
  answer(value, { kind: "ask" })
}
answer({ ["a".repeat(1000)]: 1, ["b".repeat(1000)]: 1, ["c".repeat(1000)]: 1 },
  { kind: "select", options: ["a"] })
answer(Object.fromEntries(Array.from({ length: 70 }, (_, index) => [String(index).padEnd(4000, "x"), false])),
  { kind: "json" })
console.log("Matched " + count + " pinned Smithers HumanTask validation and diagnostic cases with seed " + seed + ".")
