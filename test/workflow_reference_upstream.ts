// Run from Smithers 22e35152 with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "plan/package.json"))
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Layer = await import(pathToFileURL(require.resolve("effect/Layer")).href)
const NodeCrypto = await import(pathToFileURL(require.resolve("@effect/platform-node/NodeCrypto")).href)
const { Flow, FlowRuntime, Interpreter } = await import(join(flows, "flow/src/index.ts"))
const Node = await import(join(flows, "plan/src/Node.ts"))
const { layerWired, makeInstance } = await import(join(flows, "flow/test/MemoryFlowRuntime.ts"))
const StepKey = await import(join(flows, "plan/src/StepKey.ts"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-reference-upstream-"))
const seed = 79537
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 14
}
const paths = [
  [], ["files"], ["files", "0"], ["files", "2", "id"], ["files", "3"], ["files", "0", "length"],
  ["files", "length"], ["files", "length", "length"], ["files", "01"], ["files", "-0"], ["files", "1e0"],
  ["constructor"], ["hasOwnProperty"], ["toString"], ["__proto__", "field"], ["雪", "0"], ["01"], ["null"],
]

try {
  const database = join(scratch, "state.sqlite")
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(BunDatabase.layer({ filename: database, settings: {} }))))
  for (let index = 0; index < 72; index++) {
    const object = JSON.parse('{"__proto__":{"field":"own"},"01":true,"null":null}')
    object.files = ["path", null, { id: sample() }]
    object["雪"] = [sample(), "🚀"]
    const path = paths[index % paths.length]
    const reference = StepKey.project(object, path)
    const command = Bun.spawnSync([binary, "workflow-example", database, scratch], {
      stdin: Buffer.from(JSON.stringify({
        runId: `projection-${index}`, hostId: "reference-interop",
        definition: { name: "ReferenceInterop", concurrency: { steps: 4 }, steps: [
          { node: { id: "source", kind: "step", priority: 0, dependsOn: [] },
            action: "echo-input", input: object },
          { node: { id: "consumer", kind: "step", priority: 0, dependsOn: ["source"] },
            action: "echo-input", inputFrom: { from: "source", path } },
        ] },
      })),
    })
    if (reference === undefined) {
      assert.equal(command.exitCode, 1)
      assert.equal(command.stdout.toString(), "")
      assert.equal(command.stderr.toString(), "unresolved_reference\n")
    } else {
      assert.equal(command.exitCode, 0, command.stderr.toString())
      const result = JSON.parse(command.stdout.toString())
      assert.equal(result.status, "completed")
      assert.deepEqual(result.outputs[1].value, reference)
    }
  }
  const hostFlow = Flow.make("reference/native-template", { payload: {}, body: () => Node.succeed(null) })
  for (let index = 0; index < 24; index++) {
    const runId = `bindings-${index}`
    const data = { nested: { items: [null, { value: sample() }] }, text: `雪${sample()}` }
    const graph = Node.succeed(data).pipe(Node.bindPlanned(value => Node.succeed(
      Object.fromEntries([["__proto__", { text: value.text }], ["雪", [value.nested.items[1].value, value.nested.items[0]]],
        ["empty", null], ["literal", "null"]])
    )))
    const expected = await Effect.runPromise(Interpreter.interpret(graph).pipe(
      Effect.provideService(FlowRuntime.FlowInstance, makeInstance(hostFlow, runId)),
      Effect.provide(layerWired(Layer.empty)),
      Effect.provide(NodeCrypto.layer),
    ))
    const command = Bun.spawnSync([binary, "workflow-example", database, scratch], {
      stdin: Buffer.from(JSON.stringify({
        runId, hostId: "reference-interop",
        definition: { name: "ReferenceInterop", concurrency: { steps: 4 }, steps: [
          { node: { id: "source", kind: "step", priority: 0, dependsOn: [] }, action: "echo-input", input: data },
          { node: { id: "consumer", kind: "step", priority: 0, dependsOn: ["source"] }, action: "echo-input",
            input: JSON.parse('{"__proto__":{"text":null},"雪":[null,null],"empty":null,"literal":"null"}'),
            inputBindings: [
              { at: ["雪", "1"], from: "source", path: ["nested", "items", "0"] },
              { at: ["__proto__", "text"], from: "source", path: ["text"] },
              { at: ["雪", "0"], from: "source", path: ["nested", "items", "1", "value"] },
            ],
          },
        ] },
      })),
    })
    assert.equal(command.exitCode, 0, command.stderr.toString())
    const result = JSON.parse(command.stdout.toString())
    assert.equal(result.status, "completed")
    assert.deepEqual(result.outputs[1].value, JSON.parse(JSON.stringify(expected.value)))
  }
  console.log(`Matched 72 own-property projections and 24 nested interpreter payloads with pinned Smithers JS using seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
