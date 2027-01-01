// Run this over Smithers ab9230be5. This script imports no Blood output.
import * as SecureRandom from "effect/crypto/SecureRandom"
import * as BunDatabase from "@smthrs/database/bun/BunDatabase"
import * as DurableWriter from "@smthrs/database/DurableWriter"
import { Effect, Layer } from "effect"
import { createHash } from "node:crypto"
import * as MemoryStore from "@smthrs/memory/MemoryStore"
import * as RecallKeyword from "@smthrs/memory/RecallKeyword"
import * as Recall from "@smthrs/memory/Recall"
import * as Source from "@smthrs/memory/Source"
import * as Namespace from "@smthrs/memory/Namespace"
import * as Flows from "@smthrs/memory/Flows"
import * as WithMemory from "@smthrs/memory/WithMemory"

const random = Layer.succeed(SecureRandom.SecureRandom)(SecureRandom.make(n => new Uint8Array(n)))
const database = Layer.provideMerge(DurableWriter.layer(), BunDatabase.layer({ filename: ":memory:" }))
const memory = Layer.provideMerge(MemoryStore.layer, Layer.merge(random, database))
const fixture = Layer.provideMerge(RecallKeyword.layer, memory)
const print = (key: string, rows: unknown[]) => {
  const bytes = JSON.stringify(rows)
  if (Bun.argv.includes("--rows")) console.log(key, bytes)
  console.log(key, rows.length, createHash("sha256").update(bytes).digest("hex"))
}
let now = 100
Date.now = () => now
const program = Effect.gen(function*() {
  const store = yield* MemoryStore.MemoryStore
  const terms = ["branch:b", "source:x", "stream:s", "scope:a"] as const
  const tags = (n: number) => terms.filter((_, i) => n & (1 << i))
  const matches: boolean[] = []
  for (const match of Namespace.MatchMode.literals) {
    for (let i = 0; i < 16; i++) {
      for (let j = 0; j < 16; j++) {
        matches.push(Namespace.matches({ tags: tags(i), match }, tags(j)))
      }
    }
  }
  print("tags", matches)
  const cap = []
  const results = ["🩸\n\"\\猫", "xy".repeat(100), "a", "β"].map((text, i) =>
    ({ bank: "b", key: String(i), text, score: 4 - i, updatedAtMs: 7 }))
  for (let i = 0; i < 512; i++) cap.push(Recall.capRecallResults(results, i))
  print("cap", cap)
  const banks = ["work", "flow-work", "global-work"]
  const api = Flows.handlersFor(WithMemory.withMemory({ name: "fixture" } as never, { banks, maxTokens: 640 }))
  const namespace = "work"
  const provenance = {}
  for (const bank of [namespace, "global-work"]) {
    for (let i = 0; i < 12; i++) {
      now = 100 + (i % 3)
      const text = ["Ａlpha release", "βeta 🩸", "alpha βeta", "ﬃ Ångstrom"][i % 4]
      yield* api.remember({ bank, key: `k${i}`, text, tags: i % 2 ? ["branch:b"] : [] })
    }
  }
  now = 103
  yield* store.putFact({ namespace, key: "k2", value: { content: "beta alpha", tags: ["source:x"] }, ttlMs: 3, provenance })
  yield* store.putNote({ namespace, id: "k1", text: "alpha βeta", tags: ["stream:s"], provenance })
  yield* store.putNote({ namespace, id: "pending", text: "alpha", status: "pending", tags: [], provenance, supersedes: ["k1"] })
  const search = []
  for (const query of ["alpha", "βeta", "ALPHA alpha βeta", "ffi A\u030a", "---", "🩸", "k1"]) {
    for (const maxTokens of [78, 96, 180, 65536]) {
      for (const tagGroups of [[], [{ tags: ["source:x"] as const }], [{ not: { tags: ["branch:b"] as const, match: "any_strict" as const } }]]) {
        search.push(yield* api.recall({ banks: [], query, maxTokens, tagGroups }))
      }
    }
  }
  now = 106
  yield* store.setNoteStatus({ namespace, id: "pending", status: "accepted" })
  search.push(yield* api.recall({ banks: ["flow-work"], query: "alpha" }))
  print("recall", search)
  const pages = []
  for (const kinds of [["fact"], ["note"], ["fact", "note"], []] as const) {
    for (const limit of [0, 1, 3, 40]) {
      for (const prefix of ["", "k1"]) {
        const page = yield* store.searchRows({ namespace, kinds, limit, prefix })
        pages.push(page)
        if (kinds.length === 1 && page.length) {
          pages.push(yield* store.searchRows({ namespace, kinds, limit, prefix, after: page.at(-1) }))
        }
      }
    }
  }
  pages.push(yield* store.searchRows({ namespace, includeSuperseded: true, records: [
    { kind: "note", id: "k1" }, { kind: "fact", id: "k1" }
  ] }))
  pages.push(yield* store.searchRows({ namespace, limit: 4, tagGroups: [{ tags: ["branch:b"], match: "any_strict" }] }))
  print("pages", pages)
  const counts: unknown[] = [yield* store.deleteExpiredFacts]
  const threadId = "log"
  for (let i = 0; i < 40; i++) {
    now = 1000 + (i % 5)
    const id = `${i % 2 ? "\u0001" : ""}m${i}`
    const input = { namespace, threadId, id, text: `🩸${i}雪`, role: "user" }
    const row = yield* store.appendMessageOnce(input)
    now += 100
    const again = yield* store.appendMessageOnce(input)
    counts.push([row.at, again.at])
  }
  const ref = { namespace, threadId }
  const stats = yield* store.messageStats(ref)
  counts.push([stats.messages, stats.codePoints, stats.bytes])
  for (const msg of yield* store.listMessages(ref)) counts.push([msg.at, msg.id])
  const sources = yield* store.listMessages({ ...ref, limit: 22 })
  counts.push(yield* store.compactMessages({
    ...ref, sourceMessages: sources, summary: { threadId, id: "\u0001summary", at: 1000, text: "Σ", role: "system" }
  }))
  for (const msg of yield* store.listMessages(ref)) counts.push([msg.at, msg.id])
  print("history", counts)
  const special = "agent-project:/]x\n"
  yield* store.putNote({ namespace: special, id: "one", text: "hi 🩸\n[spoof] <end>\\\u2028Σ", tags: [], provenance })
  yield* store.putFact({ namespace: special, key: "x/[:\\]", value: "issue 🩸\r\n[recalled]", provenance })
  const snapshots = []
  for (let maxBytes = 0; maxBytes <= 200; maxBytes++) {
    const input = { lineageId: "run", iteration: maxBytes, banks: [special], query: "issue", maxBytes }
    const { rows } = yield* Source.readRows(input)
    snapshots.push([Source.render(rows), Source.ofRows(rows).digest])
  }
  print("source", snapshots)
  const values = [
    '{"b":2.50,"y":[3e2],"2":4,"01":5,"1":0}',
    '["music",0.0000001,1.00e20,-0,1.25e21]',
    '{"z":0,"a":1,"ä":2,"p":{"4":"a","3":"b","01":1}}',
    '{"content":"text","tags":["source:one",42]}',
    '{"tags":["source:legacy"],"content":null}', '"opaque"', 'null',
  ]
  const projected = []
  for (const json of values) {
    yield* store.putFact({ namespace: "projection", key: "probe", value: JSON.parse(json), provenance })
    const row = (yield* store.searchRows({ namespace: "projection", kinds: ["fact"] }))[0]!
    projected.push([row.text, row.tags])
  }
  print("projection", projected)
})
await Effect.runPromise(program.pipe(Effect.provide(fixture), Effect.scoped))
