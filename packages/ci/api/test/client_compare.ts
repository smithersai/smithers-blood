// Reference-only. No network or launched workers.
import { strict as assert } from "node:assert"
import { createHash } from "node:crypto"
import { resolve } from "node:path"

const root = process.argv[2]
if (!root) throw Error("Expected <reference packages/ci>")
const { Factory, FactoryError } = await import(resolve(root, "src/api/Client.ts"))
const { openStore, settleOperation } = await import(resolve(root, "src/factory/Commands.ts"))
const { initialSettings } = await import(resolve(root, "src/factory/Preferences.ts"))
const { canonicalDigest } = await import(resolve(root, "src/chain/Math.ts"))

const oid = "a".repeat(40)
const write = { key: "change", rev: 3 }
const calls: Record<string, unknown> = {
  status: {},
  inspect: { oid, epoch: 2, after: "o1", limit: 4 },
  queue: { after: "o2", limit: 8 },
  repairs: {},
  repair: { id: "r1", probesAfter: "a", movesAfter: "b", limit: 2 },
  cacheSignals: { source: "strict_bazel", severity: "catastrophic", limit: 1 },
  cacheSilences: { activeOnly: false, after: "o1" },
  settings: {},
  operation: { id: "op_1" },
  events: { after: 7, limit: 2 },
  attach: { ...write, history: "all" },
  sync: write,
  verify: { ...write, oid, cold: false, speculative: true },
  enqueue: { ...write, pr: 7, source: oid },
  withdraw: { ...write, pr: 7, source: oid },
  retryRepair: { ...write, id: "r1" },
  configure: { ...write, patch: { confidenceBps: 9500, budgetMinutes: null, context: false } },
  hint: { ...write, text: null },
  unsilenceCache: { ...write, silenceId: "s1", reason: "why" },
  detach: write,
}
const recorded: string[] = []
const spy = Factory.connect({
  call: async (name: string, input: unknown) => {
    recorded.push(JSON.stringify([name, input]))
    return { ok: true, value: { version: 1 } }
  }, wait: async () => false, close: async () => {},
})
for (const [name, input] of Object.entries(calls)) {
  await assert.rejects(spy[name](input), (e: any) =>
    e instanceof FactoryError && e.body.code === "unknown" && e.body.message === "The " + name + " reply is not valid.")
}
assert.equal(recorded.length, 20)
const wire = createHash("sha256").update(recorded.join("\n")).digest("hex")

const at = 1800000000000
const jobs: unknown[] = []
const backend = Factory.local({
  store: openStore(initialSettings(), {
    status: { repo: "repo", line: "main", epoch: 1 },
    revisions: [], queue: [], repairs: [], signals: [], silences: [],
  }),
  principal: { id: "owner", scopes: ["read", "run", "manage"] },
  clock: () => at, onDispatch: (job: unknown) => jobs.push(job),
})
const client = Factory.connect(backend)
const replies: unknown[] = []
async function invoke(name: string, input: unknown) {
  try { replies.push(await client[name](input)) }
  catch (e: any) { if (!(e instanceof FactoryError)) throw e; replies.push(e.body) }
}
// The first native poll finds an empty log before the first write.
await client.events({ after: 0 })
await invoke("settings", {})
await invoke("verify", { key: "bad", rev: 0, oid: "HEAD" })
await invoke("attach", { key: "attach", rev: 0 })
await invoke("sync", { key: "first", rev: 0 })
await invoke("sync", { key: "first", rev: 0 })
backend.update((line: unknown) => settleOperation(line, (replies[3] as { id: string }).id, { state: "done" }, at))
await invoke("operation", { key: "first" })
await invoke("configure", { key: "cfg", rev: 0, patch: { coldHours: 6 } })
await invoke("configure", { key: "cfg", rev: 0, patch: { coldHours: 6 } })
await invoke("configure", { key: "cfg", rev: 0, patch: { coldHours: 7 } })
await invoke("configure", { key: "stale", rev: 0, patch: { coldHours: 6 } })
await invoke("hint", { key: "hint", rev: 1, text: "private" })
await invoke("settings", {})
const events: unknown[] = []
for await (const event of client.watch({ after: 0 })) {
  events.push(event)
  if (event.seq === backend.store().log.seq) break
}
await client.close()
await invoke("settings", {})
const trace = canonicalDigest([replies, events, jobs])
console.log({ methods: recorded.length, replies: replies.length, events: events.length, jobs: jobs.length, wire, trace })
for (const [file, hash] of [["../src/client_tests.blood", wire], ["../../local/src/client_tests.blood", trace]]) {
  const native = await Bun.file(new URL(file, import.meta.url)).text()
  assert.ok(native.includes(hash), "unmatched client oracle " + hash)
}
