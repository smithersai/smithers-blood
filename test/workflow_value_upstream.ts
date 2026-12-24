// Run from the pinned Smithers source with bun --preload vibelang/bun.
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
const Layer = await import(url("effect/Layer"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const { Flow, FlowRuntime, Interpreter } = await import(join(flows, "flow/src/index.ts"))
const Node = await import(join(flows, "plan/src/Node.ts"))
const { layerWired, makeInstance } = await import(join(flows, "flow/test/MemoryFlowRuntime.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-value-upstream-"))
const flow = Flow.make("value/native", { payload: {}, body: () => Node.succeed(null) })
const seed = 79711
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 12
}
const wire = (value: unknown) => JSON.parse(JSON.stringify(value))

try {
  const database = join(scratch, "state.sqlite")
  const migration = Bun.spawnSync([binary, "database", "migrate", "--state", database, "--json"])
  assert.equal(migration.exitCode, 0, migration.stderr.toString())
  for (let index = 0; index < 48; index++) {
    const data = [null, sample(), "雪🚀", false, [sample(), "mixed", null],
      Object.fromEntries([["__proto__", null], ["item", [sample(), "🌙"]]])][index % 6]
    const input = { data }
    const fails = (Math.floor(index / 6) & 1) === 1
    const graph = Node.succeed(input).pipe(Node.bindPlanned(value =>
      fails ? Node.fail(value.data) : Node.succeed(value.data)))
    const runId = `values-${index}`
    const expected = await Effect.runPromise(Effect.exit(Interpreter.interpret(graph)).pipe(
      Effect.provideService(FlowRuntime.FlowInstance, makeInstance(flow, runId)),
      Effect.provide(layerWired(Layer.empty)),
      Effect.provide(NodeCrypto.layer),
    ))
    const command = Bun.spawnSync([binary, "workflow-example", database, scratch], {
      stdin: Buffer.from(JSON.stringify({runId, hostId: "value-interop",
        definition: {name: "ValueInterop", steps: [
          {node: {id: "source", kind: "step", priority: 0, dependsOn: []}, action: "system/succeed", input},
          {node: {id: "result", kind: "step", priority: 0, dependsOn: ["source"]},
            action: fails ? "system/fail" : "system/succeed", inputFrom: {from: "source", path: ["data"]}},
        ]},
      })),
    })
    assert.equal(command.exitCode, 0, command.stderr.toString())
    const result = JSON.parse(command.stdout.toString())
    if (Exit.isSuccess(expected)) {
      assert.equal(result.status, "completed")
      assert.deepEqual(result.outputs[1].value, wire(expected.value.value))
    } else {
      assert.equal(result.status, "failed")
      assert.deepEqual(result.cause.reasons, [{_tag: "Fail", error: wire(expected.cause.reasons[0].error)}])
    }
  }
  console.log(`Matched 48 pinned Smithers JS Succeed and Fail outcomes with seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
