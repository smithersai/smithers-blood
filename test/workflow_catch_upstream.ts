// Run from Smithers 22e35152 with bun --preload vibelang/bun.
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
const Layer: typeof import("effect/Layer") = await import(url("effect/Layer"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const { Flow, FlowRuntime, Interpreter } = await import(join(flows, "flow/src/index.ts"))
const Node = await import(join(flows, "plan/src/Node.ts"))
const { layerWired, makeInstance } = await import(join(flows, "flow/test/MemoryFlowRuntime.ts"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const binary = resolve(process.argv[2])

const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-catch-upstream-"))
const host = "catch-interop"
const seed = 79063
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 14
}
const failure = { _tag: "InvalidBuildInput" }
const asJson = (value: unknown) => JSON.parse(JSON.stringify(value))
const step = (id: string, action: string, input: unknown) =>
  ({ node: { id, kind: "step", dependsOn: [], priority: 0 }, action, input })

try {
  const database = join(scratch, "state.sqlite")
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(BunDatabase.layer({ filename: database, settings: {} }))))
  const invoke = (input: unknown) => {
    const result = Bun.spawnSync([binary, "workflow-example", database, scratch], { stdin: Buffer.from(JSON.stringify(input)) })
    assert.equal(result.exitCode, 0, result.stderr.toString())
    return JSON.parse(result.stdout.toString())
  }
  const hostFlow = Flow.make("catch/native-reference", { payload: {}, body: () => Node.succeed(null) })
  const paths = new Set<string>()
  for (let index = 0; index < 24; index++) {
    const id = `catch-interop-${index}`
    const failed = (sample() & 1) === 1
    const filter = [undefined, "InvalidBuildInput", "AnotherFailure"][sample() % 3]
    const lines = (sample() % 4) + 1
    const protectedNode = failed ? Node.fail(failure) : Node.succeed(lines)
    const recovered = filter === undefined
      ? protectedNode.pipe(Node.catch({ onFailure: (error: unknown) => Node.succeed({ recovered: error }) }))
      : protectedNode.pipe(Node.catch({
          error: Schema.Struct({ _tag: Schema.Literal(filter) }),
          onFailure: (error: unknown) => Node.succeed({ recovered: error }),
        }))
    const js = await Effect.runPromise(Effect.exit(Interpreter.interpret(recovered)).pipe(
      Effect.provideService(FlowRuntime.FlowInstance, makeInstance(hostFlow, id)),
      Effect.provide(layerWired(Layer.empty)),
      Effect.provide(NodeCrypto.layer),
    ))
    const initial = invoke({ runId: id, hostId: host, definition: { name: "CatchInterop", steps: [
      step("catch", "system/catch", {
        protected: { definition: { name: "TryInterop", steps: [
          failed ? step("try", "fail", null) : step("try", "count-lines", Array(lines).fill("item").join("\n")),
        ] }, payload: null },
        recovery: { name: "HandleInterop", steps: [step("error", "system/input", null)] },
        tag: filter,
      }),
    ] } })
    assert.equal(initial.status, "suspended")
    invoke({ runId: initial.waitingToken, hostId: host })
    let native = invoke({ runId: id, hostId: host })
    if (native.status === "suspended") {
      invoke({ runId: native.waitingToken, hostId: host })
      native = invoke({ runId: id, hostId: host })
    }
    if (Exit.isSuccess(js)) {
      assert.equal(native.status, "completed")
      const result = native.outputs[0].value[0]
      const data = result.id === "error" ? { recovered: result.value } : result.value
      assert.deepEqual(data, asJson(js.value.value))
      paths.add(result.id === "error" ? "recover" : "success")
    } else {
      assert.equal(native.status, "failed")
      assert.equal(js.cause.reasons[0]._tag, "Fail")
      assert.deepEqual(native.cause.reasons[0].error, asJson(js.cause.reasons[0].error))
      paths.add("failure")
    }
  }
  assert.deepEqual([...paths].sort(), ["failure", "recover", "success"])
  console.log(`Matched 24 pinned Smithers catch results with seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
