// Run from the pinned Smithers checkout with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "engine-store/package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Layer: typeof import("effect/Layer") = await import(url("effect/Layer"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const Interpreter = await import(join(flows, "flow/src/Interpreter.ts"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(join(flows, "database/src/DurableWriter.ts"))
const RunStore = await import(join(flows, "run-store/src/RunStore.ts"))
const SqlJournal = await import(join(flows, "journal/src/SqlJournal.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-child-upstream-"))
const seed = 78901
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 11
}

try {
  const filename = join(scratch, "state.sqlite")
  const database = BunDatabase.layer({ filename, settings: {} })
  const runs = RunStore.layer.pipe(Layer.provide(SqlJournal.layer({ capacity: 32, overflow: "reject" })),
    Layer.provide(DurableWriter.layer()), Layer.provide(database))
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(database)))
  const parent = "child-parent-1"
  const invoke = (verb: string, data: unknown) => {
    const process = Bun.spawnSync([binary, verb, filename, scratch], { stdin: Buffer.from(JSON.stringify(data)) })
    assert.equal(process.exitCode, 0, process.stderr.toString())
    return JSON.parse(process.stdout.toString())
  }
  invoke("workflow-submit", { runId: parent, definition: { name: "ChildParent", steps: [] } })
  const definition = { name: "child/child", steps: [] }
  const ids: Array<string> = []
  for (let index = 0; index < 97; index++) {
    const nodeId = index === 0 ? "root.flow.map" : `root.flow.case/${index}:雪`
    const payload = index === 0 ? { value: 4 } : { "\x00": [sample(), "🚀", null], x: sample(), "𐀀": sample() }
    const expected = await Effect.runPromise(
      Interpreter.childExecutionId(parent, nodeId, definition.name, payload).pipe(Effect.provide(NodeCrypto.layer)),
    )
    const row = invoke("workflow-child-submit", { parentRunId: parent, nodeId, payload, definition })
    assert.equal(row.runId, expected)
    assert.equal(row.status, "pending")
    ids.push(expected)
  }
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* RunStore.RunStore
    for (const id of ids) {
      const row = yield* store.get(id)
      assert.equal(row.parentRunId, parent)
      assert.equal(row.status, "pending")
      assert.equal(row.owner, null)
    }
  }).pipe(Effect.provide(runs)))
  console.log(`Matched ${ids.length} pinned child execution IDs and independently read their parent links with seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
