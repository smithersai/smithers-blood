// Run from Smithers 22e35152 with bun --preload vibelang/bun.
import { Database } from "bun:sqlite"
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "flow/package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Exit: typeof import("effect/Exit") = await import(url("effect/Exit"))
const Schema: typeof import("effect/Schema") = await import(url("effect/Schema"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const { Action, Flow, FlowRuntime, Interpreter } = await import(join(flows, "flow/src/index.ts"))
const Node = await import(join(flows, "plan/src/Node.ts"))
const { layerWired, makeInstance } = await import(join(flows, "flow/test/MemoryFlowRuntime.ts"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const binary = resolve(process.argv[2])

const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-race-upstream-"))
const host = "race-interop"
const seed = 79141
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 14
}
const failure = { _tag: "InvalidBuildInput" }
const asJson = (value: unknown) => JSON.parse(JSON.stringify(value))
const step = (id: string, action: string, input: unknown) =>
  ({ node: { id, kind: "step", dependsOn: [], priority: 0 }, action, input })
const blocked = Action.make("join-interop/block", { payload: {}, success: Schema.Number })
const cases = [
  { mode: "race", count: 1, members: ["block", "value"] },
  { mode: "race", count: 1, members: ["block", "fail"] },
  { mode: "any", count: 1, members: ["fail", "value", "fail"] },
  { mode: "any", count: 1, members: ["fail", "fail"] },
  { mode: "quorum", count: 2, members: ["value", "block", "value"] },
  { mode: "quorum", count: 2, members: ["fail", "block", "fail"] },
  { mode: "quorum", count: 2, members: ["fail", "value", "value"] },
] as const

try {
  const database = join(scratch, "state.sqlite")
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(BunDatabase.layer({ filename: database, settings: {} }))))
  const invoke = (input: unknown) => {
    const proc = Bun.spawnSync([binary, "workflow-example", database, scratch], { stdin: Buffer.from(JSON.stringify(input)) })
    assert.equal(proc.exitCode, 0, proc.stderr.toString())
    return JSON.parse(proc.stdout.toString())
  }
  const hostFlow = Flow.make("join/native-reference", { payload: {}, body: () => Node.succeed(null) })
  for (let index = 0; index < 21; index++) {
    const { mode, count, members } = cases[index % cases.length]
    const id = `join-interop-${index}`
    const entries = members.map((kind, n) => ({ kind, name: `m${n}`, value: (sample() % 4) + 1 }))
    const arms = Object.fromEntries(entries.map(({ name, kind, value }) => [name,
      kind === "value" ? Node.succeed(value) : kind === "fail" ? Node.fail(failure) : blocked.call({}),
    ]))
    const graph = mode === "race" ? Node.race(arms) : mode === "any" ? Node.any(arms) : Node.quorum(count, arms)
    const reference = await Effect.runPromise(Effect.exit(Interpreter.interpret(graph)).pipe(
      Effect.provideService(FlowRuntime.FlowInstance, makeInstance(hostFlow, id)),
      Effect.provide(layerWired(blocked.toLayer(() => Effect.never))),
      Effect.provide(NodeCrypto.layer),
    ))
    const initial = invoke({ runId: id, hostId: host, definition: { name: "RaceInterop", steps: [
      step("join", "system/race", { mode, count, members: entries.map(({ name, kind, value }) => ({
        name, child: { definition: { name: "RaceInteropMember", steps: [
          kind === "value" ? step(name, "count-lines", Array(value).fill("item").join("\n"))
            : kind === "fail" ? step(name, "fail", null) : step(name, "system/wait-for", { name: "hold" }),
        ] }, payload: null },
      })) }),
    ] } })
    assert.equal(initial.status, "suspended")
    const sql = new Database(database, { readonly: true })
    let ids: Map<string, string>
    try {
      const rows = sql.query<{ member_name: string; child_id: string }, [string]>(
        "SELECT member_name, child_id FROM flows_blood_race_members WHERE parent_id=?",
      ).all(id)
      ids = new Map(rows.map(({ member_name, child_id }) => [member_name, child_id]))
    } finally {
      sql.close()
    }
    for (const arm of entries) invoke({ runId: ids.get(arm.name), hostId: host })
    const native = invoke({ runId: id, hostId: host })
    if (Exit.isSuccess(reference)) {
      assert.equal(native.status, "completed")
      const data = native.outputs[0].value
      const actual = mode !== "quorum" ? data[0].value :
        Object.fromEntries(Object.entries(data).map(([name, values]: [string, any]) => [name, values[0].value]))
      assert.deepEqual(actual, asJson(reference.value.value))
    } else {
      assert.equal(native.status, "failed")
      assert.equal(reference.cause.reasons[0]._tag, "Fail")
      assert.deepEqual(native.cause.reasons[0].error, asJson(reference.cause.reasons[0].error))
    }
  }
  console.log(`Matched 21 pinned Smithers race, any, and quorum verdicts with seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
