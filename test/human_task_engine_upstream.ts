// Run from the pinned Smithers source workspace with its dependencies and vibelang/bun preloaded.
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

const flows = resolve(process.cwd(), "packages/smithers/flows")
const requirePinned = createRequire(join(flows, "engine-store/package.json"))
const url = (name: string) => pathToFileURL(requirePinned.resolve(name)).href
const local = (name: string) => pathToFileURL(join(flows, name)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Exit: typeof import("effect/Exit") = await import(url("effect/Exit"))
const Option: typeof import("effect/Option") = await import(url("effect/Option"))
const Layer: typeof import("effect/Layer") = await import(url("effect/Layer"))
const Schema: typeof import("effect/Schema") = await import(url("effect/Schema"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const { Flow, FlowRuntime, HumanTask, Interpreter } = await import(url("@smthrs/flow"))
const Node = await import(url("@smthrs/plan/Node"))
const { Jj } = await import(url("@smthrs/kernel"))
const { RunStore } = await import(url("@smthrs/run-store"))
const EngineStore = await import(local("engine-store/src/EngineStore.ts"))
const State = await import(local("engine-store/src/DurableEngineState.ts"))
const Boundary = await import(local("engine-store/src/StepBoundary.ts"))
const Migrations = await import(local("engine-store/src/Migrations.ts"))
const PlanInputStore = await import(local("engine-store/src/PlanInputStore.ts"))
const PlanMergeStore = await import(local("engine-store/src/PlanMergeStore.ts"))
const OwnerIdentity = await import(local("engine-store/src/OwnerIdentity.ts"))
const BunDatabase = await import(local("database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(local("database/src/DurableWriter.ts"))
const SqlJournal = await import(url("@smthrs/journal/SqlJournal"))
const SqlConsensus = await import(url("@smthrs/journal/SqlConsensus"))
const AttemptStore = await import(url("@smthrs/run-store/AttemptStore"))
const CacheStore = await import(url("@smthrs/step-cache/CacheStore"))
const PlanStore = await import(url("@smthrs/plan-store/PlanStore"))
const child = process.argv[2] === "--phase"
const binary = child ? undefined : resolve(process.argv[2])
const scratch = child ? undefined : mkdtempSync(join(realpathSync(tmpdir()), "smithers-js-native-review-"))
const filename = child ? resolve(process.argv[4]) : join(scratch!, "pinned.sqlite")
const runId = "pinned-human-review"
const reviewer = "operator"
const payload = { name: "task-review" }

const database = Layer.provideMerge(Migrations.layer, Layer.provideMerge(
  DurableWriter.layer(), BunDatabase.layer({ filename, settings: {} }),
))
const ownedStores = Layer.merge(SqlJournal.layerWith({ capacity: 1024, overflow: "reject" }), RunStore.layerWith).pipe(
  Layer.provide(SqlConsensus.layer),
)
const stores = Layer.mergeAll(ownedStores, AttemptStore.layer, CacheStore.layer, PlanStore.layer,
  PlanInputStore.layer, PlanMergeStore.layer, State.layer).pipe(
  Layer.provideMerge(database), Layer.merge(OwnerIdentity.layer),
)

const Asked = Flow.make("PinnedHumanTaskInterop", {
  payload: { name: Schema.String },
  success: Schema.Json,
  error: HumanTask.HumanTaskFailed,
  body: Node.capture(
    { humanTask: HumanTask.tag, version: 1 },
    ({ name }: { name: string }) => HumanTask.action.call({
      name, kind: "confirm", prompt: "Ship it?", allowedPrincipals: ["operator"], timeoutMs: 60_000, maxAttempts: 3,
    }),
  ),
})

const jj = Jj.make({
  snapshot: () => Effect.succeed({ commitId: "pinned-interop" as never, changeId: "pinned-interop" as never }),
  restore: () => Effect.void,
  diff: () => Effect.succeed(""),
  workspaceAdd: () => Effect.void,
  workspaceForget: () => Effect.void,
  status: () => Effect.succeed(""),
})

const makeEngine = EngineStore.make({
  owner: { hostId: "pinned-host" },
  journalSource: "pinned-human-task-interop",
  isAlive: () => Effect.succeed(false),
  sweep: { host: runId },
})

function phase<A>(body: (engine: any) => Effect.Effect<A, any, any>) {
  return Effect.scoped(Effect.gen(function*() {
    const engine = yield* makeEngine
    return yield* body(engine).pipe(Effect.provide(Interpreter.layerWithImplementations(Asked, Layer.empty).pipe(
      Layer.provideMerge(Layer.succeed(FlowRuntime.FlowRuntime, engine)),
    )))
  }))
}

function waitFor(status: string, attempt?: number) {
  return Effect.gen(function*() {
    const rows = yield* RunStore.RunStore
    const state = yield* State.DurableEngineState
    for (let tick = 0; tick < 400; tick++) {
      const row = yield* rows.get(runId)
      const parked = Option.getOrNull(yield* state.waiting(runId))
      if (row.status === status && (attempt === undefined || parked?.request?.attempt === attempt)) return parked
      yield* Effect.sleep("10 millis")
    }
    return yield* Effect.die(new Error("JS runtime did not reach " + status + " on attempt " + attempt))
  })
}

function record(token: string, value: unknown, principal = reviewer): string {
  assert.ok(binary)
  const result = Bun.spawnSync([binary, "human-task", "answer", "--state", filename, "--principal", principal, "--json"],
    { stdin: Buffer.from(JSON.stringify({ token, value })) })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  return JSON.parse(result.stdout.toString())._tag
}

function runEffect<A>(effect: Effect.Effect<A, any, any>): Promise<A> {
  return Effect.runPromise(effect.pipe(
    Effect.provideService(Jj.Jj, jj),
    Effect.provide(Boundary.layerTest()),
    Effect.provide(stores),
    Effect.provide(NodeCrypto.layer),
  ))
}

const reportPrefix = "SMITHERS_PHASE_RESULT="

if (child) {
  const result = await runEffect(phase((engine) => Effect.gen(function*() {
    if (process.argv[3] === "park") {
      yield* Effect.orDie(Asked.execute(payload, { executionId: runId, discard: true }))
      const parked = yield* waitFor("suspended", 1)
      assert.equal(parked.reason, "approval")
      assert.deepEqual(parked.request.allowedPrincipals, [reviewer])
      return parked.token
    }
    yield* engine.resume(Asked, runId)
    if (process.argv[3] === "reask") {
      const next = yield* waitFor("suspended", 2)
      return next.token
    }
    assert.equal(process.argv[3], "settle")
    yield* waitFor("completed")
    const result = Option.getOrThrow(yield* Asked.poll(runId))
    assert.equal(result._tag, "Complete")
    assert.ok(Exit.isSuccess(result.exit))
    return result.exit.value
  })))
  console.log(reportPrefix + JSON.stringify({ pid: process.pid, result }))
} else {
  function processPhase(verb: string): { pid: number, result: unknown } {
    const result = Bun.spawnSync([process.execPath, "--preload", "vibelang/bun", fileURLToPath(import.meta.url),
      "--phase", verb, filename])
    assert.equal(result.exitCode, 0, result.stderr.toString() + result.stdout.toString())
    const report = result.stdout.toString().split("\n").find(line => line.startsWith(reportPrefix))
    assert.ok(report, result.stdout.toString())
    return JSON.parse(report.slice(reportPrefix.length))
  }
  try {
    const first = processPhase("park")
    assert.equal(typeof first.result, "string")
    const firstToken = first.result as string
    assert.equal(record(firstToken, true, "stranger"), "Forbidden")
    // The original JS interpreter accepts bounded answers into the deferred,
    // then validates the answer in its own activation and records the refusal.
    assert.equal(record(firstToken, "wait"), "Completed")
    const second = processPhase("reask")
    assert.equal(typeof second.result, "string")
    const secondToken = second.result as string
    assert.notEqual(secondToken, firstToken)
    assert.equal(record(firstToken, true), "NotWaiting")
    assert.equal(record(secondToken, true), "Completed")
    const third = processPhase("settle")
    assert.equal(third.result, true)
    assert.equal(new Set([first.pid, second.pid, third.pid]).size, 3)
    console.log("The pinned JavaScript engine parked, re-asked, and resumed across three processes with native Blood answers.")
  } finally {
    rmSync(scratch!, { recursive: true, force: true })
  }
}
