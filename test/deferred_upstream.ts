// Run from the pinned Smithers checkout after installing its dependencies.
import assert from "node:assert/strict"
import { Database } from "bun:sqlite"
import { mkdirSync, mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve(process.cwd(), "packages/smithers/flows")
const require = createRequire(join(flows, "engine-store/package.json"))
const effectModule = (specifier: string) => pathToFileURL(require.resolve(specifier)).href
const Effect: typeof import("effect/Effect") = await import(effectModule("effect/Effect"))
const Exit: typeof import("effect/Exit") = await import(effectModule("effect/Exit"))
const Schema: typeof import("effect/Schema") = await import(effectModule("effect/Schema"))
const Option: typeof import("effect/Option") = await import(effectModule("effect/Option"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const ClockFold = await import(join(flows, "engine-store/src/DeferredClockFold.ts"))
const EngineState = await import(join(flows, "engine-store/src/DurableEngineState.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(join(flows, "database/src/DurableWriter.ts"))
const JournalEvent = await import(join(flows, "journal/src/JournalEvent.ts"))
const HumanTask = await import(join(flows, "flow/src/HumanTask.ts"))
const DurableDeferred = await import(join(flows, "flow/src/DurableDeferred.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "smithers-deferred-upstream-"))

try {
  const filename = join(scratch, "migrated.sqlite")
  const database = BunDatabase.layer({ filename, settings: {} })
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(database)))
  const engine = <A, E>(f: (state: any) => Effect.Effect<A, E>) =>
    Effect.runPromise(Effect.flatMap(EngineState.make, f).pipe(
      Effect.provide(DurableWriter.layer()), Effect.provide(database),
    ))
  const encoded = (value: unknown) => JSON.parse(JSON.stringify(value))
  const native = (operation: string, body: object) => {
    const result = Bun.spawnSync([binary, "deferred", operation, "--state", filename, "--json"], {
      stdin: Buffer.from(JSON.stringify(body)),
    })
    assert.equal(result.exitCode, 0, result.stderr.toString())
    return JSON.parse(result.stdout.toString())
  }
  const address = { flowName: "Pinned/雪🚀", executionId: "deferred-native", deferredName: "WaitFor/review" }
  const reverse = { ...address, executionId: "deferred-javascript" }
  const token = (value: typeof address) => Buffer.from(
    JSON.stringify([value.flowName, value.executionId, value.deferredName]),
  ).toString("base64url")
  const db = new Database(filename)
  const nativeEntries = (run: string) => {
    const result = Bun.spawnSync([binary, "journal", "entries", run, "--state", filename, "--json"])
    assert.equal(result.exitCode, 0, result.stderr.toString())
    return JSON.parse(result.stdout.toString()).entries
  }
  try {
    for (const item of [address, reverse]) {
      db.query(`INSERT INTO flows_runs (run_id, status, created_at_ms, state_json, waiting_reason, waiting_token)
        VALUES (?, 'suspended', 1, ?, 'event', ?)`).run(
        item.executionId, JSON.stringify({ flowName: item.flowName }), token(item),
      )
    }
    const value = { reply: ["approved", null, { limit: 4 }] }
    const delivered = native("signal", { token: token(address), value, metadata: null })
    assert.equal(delivered._tag, "Completed")
    const exitSchema = Schema.Exit(Schema.Json, Schema.Json, Schema.Defect())
    assert.deepEqual(delivered.completion.exit, encoded(Schema.encodeSync(exitSchema)(Exit.succeed(value))))
    const [javascriptCompletion, duplicate] = await engine((state) => Effect.gen(function*() {
      const previous = Option.getOrThrow(yield* state.deferred(address))
      const duplicate = yield* state.completeDeferred({ ...address, exit: Exit.succeed("other"), completedAtMs: 33 })
      return [previous, duplicate] as const
    }))
    assert.deepEqual(encoded(javascriptCompletion), delivered.completion)
    assert.equal(duplicate._tag, "Existing")
    assert.deepEqual(encoded(duplicate.row), delivered.completion)
    const persisted = db.query(`SELECT exit_json, metadata_json FROM flows_deferred_completions
      WHERE execution_id = ?`).get(address.executionId) as { exit_json: string; metadata_json: string }
    const event = db.query(`SELECT payload_json FROM flows_journal_events
      WHERE run_id = ? AND event_type = 'flows.engine.deferred-completed'`).get(address.executionId) as { payload_json: string }
    assert.deepEqual(duplicate.digest, {
      exit: JournalEvent.contentDigest(persisted.exit_json), metadata: JournalEvent.contentDigest(persisted.metadata_json),
    })
    assert.equal(JSON.parse(event.payload_json).exitDigest, duplicate.digest.exit)
    assert.equal(JSON.parse(event.payload_json).metadataDigest, duplicate.digest.metadata)

    const reviewer = "release-reviewer"
    const question = { task: "human", name: "release#🚢", kind: "confirm", prompt: "Release?",
      attempt: 2, maxAttempts: 8, allowedPrincipals: [reviewer] }
    const approval = {
      flowName: address.flowName,
      executionId: "blood-approval-on-pinned-schema",
      deferredName: HumanTask.deferred(question.name, question.attempt).name,
    }
    const approvalToken = new DurableDeferred.TokenParsed(approval).asToken
    const requested = JSON.stringify(question)
    db.query(`INSERT INTO flows_runs (run_id, status, created_at_ms, state_json, waiting_reason, waiting_token, waiting_request)
      VALUES (?, 'suspended', 1, ?, 'approval', ?, ?)`).run(
      approval.executionId, JSON.stringify({ flowName: approval.flowName }), approvalToken, requested,
    )
    const readPark = Option.getOrThrow(await engine((state) => state.waiting(approval.executionId)))
    assert.deepEqual(readPark.request, question)
    assert.equal(readPark.token, approvalToken)
    const answer = Bun.spawnSync(
      [binary, "human-task", "answer", "--state", filename, "--principal", reviewer, "--json"],
      { stdin: Buffer.from(JSON.stringify({ token: approvalToken, value: true })) },
    )
    assert.equal(answer.exitCode, 0, answer.stderr.toString())
    assert.deepEqual(JSON.parse(answer.stdout.toString()), { _tag: "Completed" })
    const approvalWinner = Option.getOrThrow(await engine((state) => state.deferred(approval)))
    assert.deepEqual(encoded(approvalWinner.exit), encoded(Schema.encodeSync(exitSchema)(Exit.succeed(true))))
    const repeated = await engine((state) => state.completeDeferred({ ...approval, exit: Exit.succeed(false), completedAtMs: 44 }))
    assert.equal(repeated._tag, "Existing")
    assert.deepEqual(encoded(repeated.row), encoded(approvalWinner))

    const original = await engine((state) => state.completeDeferred({
      ...reverse, exit: Exit.fail({ issue: "rejected" }), completedAtMs: 33,
    }))
    assert.equal(original._tag, "Completed")
    assert.deepEqual(native("get", { token: token(reverse) }), encoded(original.row))
    assert.deepEqual(native("signal", { token: token(reverse), value: "cannot overwrite" }), {
      _tag: "Existing", completion: encoded(original.row),
    })
    const observations = join(scratch, "observations")
    mkdirSync(observations)
    const request = { runId: "engine-migrated-park", hostId: "local", definition: {
      name: address.flowName,
      steps: [{ node: { id: "review", kind: "step", priority: 0, dependsOn: [] },
        action: "system/wait-for", input: { name: "review" } }],
    } }
    const drive = (input: object) => {
      const result = Bun.spawnSync([binary, "workflow-example", filename, observations], {
        stdin: Buffer.from(JSON.stringify(input)),
      })
      assert.equal(result.exitCode, 0, result.stderr.toString())
      return JSON.parse(result.stdout.toString())
    }
    const waiting = drive(request)
    const parkedAddress = { ...address, executionId: request.runId }
    assert.equal(waiting.waitingToken, token(parkedAddress))
    const upstreamPark = await engine((state) => state.waiting(request.runId))
    assert.deepEqual(Option.getOrThrow(upstreamPark), { runId: request.runId, reason: "event", token: waiting.waitingToken, wakeAt: null })
    const upstreamSignal = await engine((state) => state.completeDeferred({
      ...parkedAddress, exit: Exit.succeed({ through: "JavaScript" }), completedAtMs: 47,
    }))
    assert.equal(upstreamSignal._tag, "Completed")
    assert.deepEqual(drive({ runId: request.runId, hostId: request.hostId }), {
      status: "completed", outputs: [{ id: "review", value: { through: "JavaScript" } }],
    })
    const consumed = db.query(`SELECT consumed_at_ms FROM flows_deferred_completions
      WHERE execution_id = ?`).get(request.runId) as { consumed_at_ms: number | null }
    assert.equal(typeof consumed.consumed_at_ms, "number")

    const reviewRun = "engine-migrated-native-review"
    const reviewRequest = { runId: reviewRun, hostId: request.hostId, definition: {
      name: address.flowName,
      steps: [{ node: { id: "approval", kind: "step", priority: 0, dependsOn: [] },
        action: "system/human-task", input: { name: "deploy", kind: "confirm", prompt: "Release?", timeoutMs: 15000 } }],
    } }
    const nativeReview = drive(reviewRequest)
    const expectedApproval = { flowName: address.flowName, executionId: reviewRun,
      deferredName: HumanTask.deferred("deploy", 1).name }
    assert.equal(nativeReview.waitingToken, new DurableDeferred.TokenParsed(expectedApproval).asToken)
    const nativeRequest = Option.getOrThrow(await engine((state) => state.waiting(reviewRun)))
    assert.deepEqual(nativeRequest, { runId: reviewRun, reason: "approval", token: nativeReview.waitingToken,
      wakeAt: nativeReview.wakeAt,
      request: { task: "human", name: "deploy", kind: "confirm", prompt: "Release?", attempt: 1, maxAttempts: 10 } })
    const replyByJavaScript = await engine((state) => state.completeDeferred({
      ...expectedApproval, exit: Exit.succeed(true), completedAtMs: Date.now(),
    }))
    assert.equal(replyByJavaScript._tag, "Completed")
    assert.deepEqual(drive({ runId: reviewRun, hostId: request.hostId }), {
      status: "completed", outputs: [{ id: "approval", value: true }],
    })
    const raceAnswer = Option.getOrThrow(await engine((state) => state.deferred({
      ...expectedApproval, deferredName: "raceAll/HumanTask/deploy#1",
    })))
    assert.deepEqual(encoded(raceAnswer.exit), encoded(Schema.encodeSync(exitSchema)(
      Exit.succeed({ _tag: "answered", value: true }),
    )))

    const timerRun = "engine-migrated-timer"
    const sleep = { runId: timerRun, hostId: request.hostId, definition: {
      name: address.flowName,
      steps: [{ node: { id: "timer", kind: "step", priority: 0, dependsOn: [] },
        action: "system/sleep", input: { millis: 150.25 } }],
    } }
    const asleep = drive(sleep)
    assert.equal(asleep.status, "suspended")
    const scheduled = db.query("SELECT clock_name FROM flows_clock_deadlines WHERE execution_id = ?")
      .get(timerRun) as { clock_name: string }
    const clockAddress = { flowName: address.flowName, executionId: timerRun, clockName: scheduled.clock_name }
    const firstClock = Option.getOrThrow(await engine((state) => state.clock(clockAddress)))
    assert.equal(firstClock.dueAtMs, asleep.wakeAt)
    assert.equal(firstClock.completedAtMs, null)
    while (Date.now() < asleep.wakeAt) await Bun.sleep(15)
    assert.deepEqual(drive({ runId: timerRun, hostId: request.hostId }), {
      status: "completed", outputs: [{ id: "timer", value: null }],
    })
    const journal = nativeEntries(timerRun)
    const fromJournal = ClockFold.encode(journal.reduce(ClockFold.reduce, ClockFold.initial))
    const stored = Option.getOrThrow(await engine((state) => state.clock(clockAddress)))
    assert.deepEqual(fromJournal.clocks, [stored])
    assert.equal(fromJournal.deferreds.length, 1)
    const timerCompletion = fromJournal.deferreds[0]
    const timerRow = db.query(`SELECT exit_json, metadata_json, completed_at_ms, consumed_at_ms
      FROM flows_deferred_completions WHERE execution_id = ?`).get(timerRun) as {
        exit_json: string; metadata_json: string; completed_at_ms: number; consumed_at_ms: number
      }
    assert.deepEqual(timerCompletion, {
      flowName: address.flowName, executionId: timerRun, deferredName: stored.deferredName,
      exitDigest: JournalEvent.contentDigest(timerRow.exit_json),
      metadataDigest: JournalEvent.contentDigest(timerRow.metadata_json),
      completedAtMs: timerRow.completed_at_ms, consumedAtMs: timerRow.consumed_at_ms,
    })
    assert.deepEqual(JSON.parse(timerRow.exit_json), encoded(Exit.void))


  } finally {
    db.close()
  }
  console.log("Pinned DurableEngineState read native event and approval winners. The native runner resumed on a JavaScript completion and the pinned clock fold reproduced the native timer state.")
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
