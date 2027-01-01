// Reference-only test. All production schemas, validation and commands run in Blood.
import { strict as assert } from "node:assert"
import { resolve } from "node:path"

const [binary, source] = process.argv.slice(2)
if (!binary || !source) throw Error("Expected <smithers-ci> <packages/ci>")
const cli = resolve(binary)
const schema = await import(resolve(source, "src/api/Schema.ts"))
const decoder = await import(resolve(source, "src/api/SemanticDecode.ts"))
const fixtures = await import(resolve(source, "test/api/fixtures.ts"))
const { execute } = await import(resolve(source, "src/factory/Commands.ts"))
const { NOW, store, proof, coldProof, tipRevision, unrunRevision, signals, queue, groupOf, repair, silence } = fixtures

function run(args: string[], request?: unknown) {
  const cmd = [cli, "factory", ...args]
  const p = Bun.spawnSync({ cmd, stdin: request === undefined ? "ignore" : Buffer.from(JSON.stringify(request)) })
  assert.equal(p.stderr.toString(), "", args.join(" "))
  const result = JSON.parse(p.stdout.toString())
  assert.equal(p.exitCode, args[0] === "validate" && result.length ? 1 : 0)
  return result
}

const catalog = run(["schema"])
assert.deepEqual(catalog, {
  methods: schema.METHODS, scopes: schema.SCOPES, eventTypes: schema.EVENT_TYPES,
  errorCodes: schema.ERROR_CODES, definitions: Object.keys(schema.D), tools: schema.tools(schema.SCOPES),
  resourcePrefix: schema.RESOURCE_PREFIX, fixedResources: schema.FIXED_RESOURCES,
  resourceTemplates: schema.RESOURCE_TEMPLATES,
})
assert.equal(JSON.stringify(catalog.tools), JSON.stringify(schema.tools(schema.SCOPES)), "MCP bytes")
for (const name of Object.keys(schema.D)) assert.deepEqual(run(["schema", "body", name]), schema.body(name), name)
for (const name of schema.METHODS) for (const side of ["input", "output"]) {
  assert.deepEqual(run(["schema", side, name]), schema[side](name), name)
}

let count = 0, accepted = 0
function compare(side: "input" | "output" | "body", name: string, value: unknown) {
  const request = JSON.parse(JSON.stringify(value))
  const kind = { input: "decodeInput", output: "decodeOutput", body: "decodeBody" }[side]
  const expected = decoder[kind](name, request)
  const issues = run(["validate", side, name], request)
  assert.deepEqual(issues, expected.ok ? [] : expected.issues, [side, name, count].join(" "))
  if (expected.ok) accepted++
  count++
}
function matrix(side: "input" | "output" | "body", name: string, value: any) {
  compare(side, name, value)
  compare(side, name, { ...value, unexpected: "field" })
  for (const key of Object.keys(value)) {
    const absent = { ...value }
    delete absent[key]
    compare(side, name, absent)
    compare(side, name, { ...value, [key]: [] })
  }
}
const write = { key: "k", rev: 0 }
const oid = tipRevision.oid
const inputs: Record<string, any> = {
  status: {}, inspect: { oid, limit: 10 }, queue: {}, repairs: {}, repair: { id: repair.id },
  cacheSignals: { severity: "catastrophic" }, cacheSilences: { activeOnly: true },
  settings: {}, operation: { key: "k" }, events: { after: 0, limit: 100 },
  attach: { ...write, history: "all" }, sync: write, verify: { ...write, oid, cold: true },
  enqueue: { ...write, pr: 1, source: oid }, withdraw: { ...write, pr: 1, source: oid },
  retryRepair: { ...write, id: repair.id }, configure: { ...write, patch: { coldHours: 7 } },
  hint: { ...write, text: "影🩸e\u0301" }, unsilenceCache: { ...write, silenceId: "sil-019", reason: "Retry" },
  detach: write,
}
for (const speculative of [true, false, null, "true", 1]) {
  compare("input", "verify", { ...inputs.verify, speculative })
}
const principal = { id: "tester", scopes: schema.SCOPES }
for (const name of schema.METHODS) {
  matrix("input", name, inputs[name])
  const base = execute(store(), principal, "verify", inputs.verify, NOW, "r")
  const line = name === "operation" || name === "events" ? base.store : store()
  const response = execute(line, principal, name, inputs[name], NOW, "r")
  assert(response.outcome.ok, name)
  matrix("output", name, response.outcome.value)
  for (const row of response.store.log.events) compare("body", "Event", row.event)
}
for (const [name, value] of [
  ["Proof", proof], ["Proof", coldProof], ["Repair", repair], ["ApprovedGroup", groupOf(1)],
  ["Revision", unrunRevision], ["Revision", tipRevision], ["Item", queue[0]], ["CacheSilence", silence("s")],
  ...signals.map((row: unknown) => ["CacheSignal", row]),
]) matrix("body", name, value)

compare("body", "Item", { ...queue[0], commits: [] })
compare("body", "Proof", { ...coldProof, counts: { ...coldProof.counts, passedFresh: 19, reused: 1 } })
compare("body", "Proof", { ...proof, counts: { ...proof.counts, passedFresh: 17 } })
compare("body", "ApprovedGroup", { ...groupOf(1), depth: 3 })
compare("body", "Revision", { ...tipRevision, proof, verification: "verified" })
compare("body", "Revision", { ...tipRevision, proof: { ...proof, oid } })
compare("body", "CacheSignal", { ...signals[2], silenceId: null })
compare("body", "CacheSignal", { ...signals[1], fixSummary: null })
console.log(`All 65 standalone schemas and the tool catalog match. ${count} validations, ${accepted} accepted, ${count-accepted} refused.`)
