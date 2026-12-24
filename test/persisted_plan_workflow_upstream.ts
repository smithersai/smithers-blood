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
const Schema = await import(url("effect/Schema"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const { Action, Flow, FlowRuntime, Graph, Interpreter } = await import(join(flows, "flow/src/index.ts"))
const Node = await import(join(flows, "plan/src/Node.ts"))
const Plan = await import(join(flows, "plan/src/Plan.ts"))
const { layerWired, makeInstance } = await import(join(flows, "flow/test/MemoryFlowRuntime.ts"))

const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-plan-workflow-upstream-"))
const seed = 79739
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 12
}
const wire = (x: unknown) => JSON.parse(JSON.stringify(x))
function invoke(args: string[], input?: unknown, error?: string) {
  const result = Bun.spawnSync([binary, ...args], {stdin: input === undefined ? undefined : Buffer.from(JSON.stringify(input))})
  if (error !== undefined) {
    assert.equal(result.exitCode, 1)
    assert.equal(result.stdout.toString(), "")
    assert.equal(result.stderr.toString(), error + "\n")
    return
  }
  assert.equal(result.exitCode, 0, result.stderr.toString())
  return JSON.parse(result.stdout.toString())
}

try {
  const db = join(scratch, "state.sqlite")
  const drive = ["workflow-example", db, scratch]
  invoke(["database", "migrate", "--state", db, "--json"])
  for (let index = 0; index < 24; index++) {
    const name = `pure/${index}`
    const failed = index % 4 === 1
    const value = { words: ["雪", "🚀", null], count: sample() }
    const body = () => Node.andThen(Node.succeed("barrier"), Node.succeed(value).pipe(Node.bindPlanned(input =>
      failed ? Node.fail({_tag: "Rejected", sample: input.count}) : Node.all(
        Object.fromEntries([["__proto__", Node.succeed(input.words[2])],
          ["mixed.𐐀", Node.succeed({"": input, "𐐀": [input.words[1], input.count, input.count], untouched: null})],
          ["copy", Node.succeed(input)]])
      ))))
    const declared = Flow.make(name, {payload: {}, body})
    const root = index % 2 === 0 ? "root" : `entry/${index}`
    const graph = Graph.build(declared, {}, {root})
    const plan = await Effect.runPromise(
      Plan.compile({planId: name, flow: name, nodes: Graph.drafts(graph)}).pipe(Effect.provide(NodeCrypto.layer)),
    )
    const projected = invoke(["plan", "workflow", root], wire(plan))
    assert.equal(projected.planId, plan.planId)
    assert.equal(projected.planDigest, plan.digest)
    assert.equal(projected.resultNode, root)
    const runId = `imported-${index}`
    const request = { runId, hostId: "interop", definition: projected.definition }
    const observed = invoke(drive, request)
    const expected = await Effect.runPromise(Effect.exit(Interpreter.interpret(body())).pipe(
      Effect.provideService(FlowRuntime.FlowInstance, makeInstance(declared, runId)),
      Effect.provide(layerWired(Layer.empty)),
      Effect.provide(NodeCrypto.layer),
    ))
    if (Exit.isSuccess(expected)) {
      assert.equal(observed.status, "completed")
      assert.deepEqual(observed.outputs.find(item => item.id === root).value, wire(expected.value.value))
    } else {
      assert.equal(observed.status, "failed")
      assert.deepEqual(observed.cause.reasons, [{_tag: "Fail", error: wire(expected.cause.reasons[0].error)}])
    }
    assert.deepEqual(invoke(drive, {runId, hostId: request.hostId}), observed)
  }
  const unsupported = Graph.build(Node.succeed(4).pipe(Node.map(value => value + 1)))
  const plan = await Effect.runPromise(Plan.compile({
    planId: "has-closure", flow: "has-closure", nodes: Graph.drafts(unsupported),
  }).pipe(Effect.provide(NodeCrypto.layer)))
  invoke(["plan", "workflow"], wire(plan), "unsupported_workflow_node")
  const lines = Action.make("portable-count-lines", {
    payload: {text: Schema.String}, success: Schema.Int,
    error: Schema.TaggedStruct("InvalidBuildInput", {}), tier: "sealed", implementationVersion: "1",
  })
  const registered = lines.toLayer(({text}) => Effect.succeed(text === "" ? 0 : text.split("\n").length),
    {implementationVersion: "1"})
  for (let index = 0; index < 16; index++) {
    const input = Array.from({length: sample() % 8}, (_, n) => `line-${n}雪🚀`).join("\n")
    const graph = Node.succeed({text: input}).pipe(Node.bindPlanned(value => lines.call({text: value.text})))
    const flow = Flow.make("action/ported", {payload: {}, body: () => graph})
    const runId = `imported-action-${index}`
    const plan = await Effect.runPromise(Plan.compile({
      planId: runId, flow: flow._tag, nodes: Graph.drafts(Graph.build(flow, {})),
    }).pipe(Effect.provide(NodeCrypto.layer)))
    const projected = invoke(["plan", "workflow"], wire(plan))
    const action = projected.definition.steps.find(step => step.action === "portable-count-lines")
    assert.equal(action.importedContract.version, "1")
    assert.equal(action.inputBindings.length, 1)
    const expected = await Effect.runPromise(Interpreter.interpret(graph).pipe(
      Effect.provideService(FlowRuntime.FlowInstance, makeInstance(flow, runId)),
      Effect.provide(layerWired(registered)),
      Effect.provide(NodeCrypto.layer),
    ))
    const request = {runId, hostId: "interop", definition: projected.definition}
    const result = invoke(drive, request)
    assert.equal(result.status, "completed")
    assert.equal(result.outputs.find(item => item.id === "root").value, expected.value)
    assert.deepEqual(invoke(drive, {runId, hostId: request.hostId}), result)
  }
  console.log(`Lowered and ran 24 pure and 16 attested-action Smithers JS plans with seed ${seed}, matching the pinned interpreter.`)
} finally {
  rmSync(scratch, { recursive: true })
}
