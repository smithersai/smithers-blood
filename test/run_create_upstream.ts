// Run from the pinned Smithers checkout after installing its dependencies.
import { Database } from "bun:sqlite"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"
import assert from "node:assert/strict"

const flows = resolve(process.cwd(), "packages/smithers/flows")
const require = createRequire(join(flows, "run-store/package.json"))
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const EffectLayer: typeof import("effect/Layer") = await import(pathToFileURL(require.resolve("effect/Layer")).href)
const modules = {
  migrations: await import(join(flows, "engine-store/src/Migrations.ts")),
  sqlite: await import(join(flows, "database/src/bun/BunDatabase.ts")),
  writer: await import(join(flows, "database/src/DurableWriter.ts")),
  runs: await import(join(flows, "run-store/src/RunStore.ts")),
  attempts: await import(join(flows, "run-store/src/AttemptStore.ts")),
  attemptProbe: await import(join(flows, "engine-store/src/internal/AttemptProbe.ts")),
  journal: await import(join(flows, "journal/src/Journal.ts")),
  journalEvent: await import(join(flows, "journal/src/JournalEvent.ts")),
  sqlJournal: await import(join(flows, "journal/src/SqlJournal.ts")),
}
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "smithers-create-upstream-"))

try {
  const filename = join(scratch, "migrated.sqlite")
  const sqlite = modules.sqlite.layer({ filename, settings: {} })
  const runStore = EffectLayer.mergeAll(
    modules.runs.layer, modules.attempts.layer, modules.sqlJournal.layer({ capacity: 32, overflow: "reject" }),
  )
    .pipe(EffectLayer.provide(modules.writer.layer()), EffectLayer.provide(sqlite))
  const migrations = await Effect.runPromise(modules.migrations.run.pipe(Effect.provide(sqlite)))
  assert(migrations.some(([id]: [number, string]) => id === 3011))

  const data = ' { "flowName": "blood-created", "payload": ["🚀",0,true] } '
  const create = Bun.spawnSync([binary, "runs", "create", "blood-parent", "--state", filename, "--json"], {
    stdin: Buffer.from(data),
  })
  assert.equal(create.exitCode, 0, create.stderr.toString())
  const created = JSON.parse(create.stdout.toString())

  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    const row = yield* store.get("blood-parent")
    assert.equal(row.status, "pending")
    assert.equal(row.stateJson, data)
    assert.equal(row.createdAtMs, created.createdAtMs)
    yield* store.create("js-round", '{"flowName":"js-created"}', {
      parentRunId: "blood-parent",
      lineageId: "blood-parent",
      roundOrdinal: 1,
    })
  }).pipe(Effect.provide(runStore)))

  const read = Bun.spawnSync([binary, "runs", "get", "js-round", "--state", filename, "--json"])
  assert.equal(read.exitCode, 0, read.stderr.toString())
  const record = JSON.parse(read.stdout.toString())
  assert.equal(record.status, "pending")
  assert.equal(record.parentRunId, "blood-parent")
  assert.equal(record.lineageId, "blood-parent")
  assert.equal(record.roundOrdinal, 1)

  const cancel = Bun.spawnSync([binary, "runs", "cancel", "js-round", "--state", filename, "--json"])
  assert.equal(cancel.exitCode, 0, cancel.stderr.toString())
  const requested = JSON.parse(cancel.stdout.toString())
  assert.equal(requested._tag, "CancelRequested")
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    assert.deepEqual(yield* store.requestCancel("js-round", requested.requestedAtMs + 1), {
      _tag: "AlreadyRequested", requestedAtMs: requested.requestedAtMs,
    })
    assert.deepEqual(yield* store.requestCancel("blood-parent", requested.requestedAtMs), {
      _tag: "CancelRequested", requestedAtMs: requested.requestedAtMs,
    })
  }).pipe(Effect.provide(runStore)))
  const retry = Bun.spawnSync([binary, "runs", "cancel", "blood-parent", "--state", filename, "--json"])
  assert.equal(retry.exitCode, 0, retry.stderr.toString())
  assert.deepEqual(JSON.parse(retry.stdout.toString()), {
    _tag: "AlreadyRequested", requestedAtMs: requested.requestedAtMs,
  })

  const db = new Database(filename, { readonly: true })
  try {
    const rows = db.query<{ revision: number; deleted: number; execution_flow: string }, []>(`
      SELECT c.revision, c.deleted, r.execution_flow FROM flows_run_changes AS c
      JOIN flows_runs AS r ON r.run_id = c.run_id ORDER BY c.revision
    `).all()
    assert.equal(rows.length, 2)
    assert.deepEqual(rows[0], { revision: created.revision + 3, deleted: 0, execution_flow: "js-created" })
    assert.deepEqual(rows[1], { revision: created.revision + 4, deleted: 0, execution_flow: "blood-created" })
  } finally {
    db.close()
  }

  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    for (const round of [2, 3]) {
      yield* store.create(`js-round-${round}`, '{"flowName":"another-round"}', {
        parentRunId: "js-round", lineageId: "blood-parent", roundOrdinal: round,
      })
    }
  }).pipe(Effect.provide(runStore)))
  const lineage = Bun.spawnSync([binary, "runs", "cancel", "js-round-2", "--state", filename, "--json", "--lineage"])
  assert.equal(lineage.exitCode, 0, lineage.stderr.toString())
  const batch = JSON.parse(lineage.stdout.toString())
  assert.equal(batch._tag, "CancelRequested")
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    assert.deepEqual(yield* store.requestCancelLineage("blood-parent", batch.requestedAtMs + 1), {
      _tag: "AlreadyRequested", requestedAtMs: batch.requestedAtMs,
    })
    for (const round of [2, 3]) {
      const row = yield* store.get(`js-round-${round}`)
      assert.equal(row.cancelRequestedAtMs, batch.requestedAtMs)
    }
  }).pipe(Effect.provide(runStore)))

  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    const journal = yield* modules.journal.Journal
    const expected = { status: "pending", owner: null, heartbeatAtMs: null } as const
    const claimant = { hostId: "fixture-cross-雪", pid: 19, nonce: "fixture-cross-incarnation" }
    const invoke = (verb: string, runId: string, extra: object) => {
      const command = Bun.spawnSync([binary, "runs", verb, runId, "--state", filename, "--json"], {
        stdin: Buffer.from(JSON.stringify({ claimant, ...extra })),
      })
      assert.equal(command.exitCode, 0, command.stderr.toString())
      return JSON.parse(command.stdout.toString())
    }
    for (const [runId, firstWriter] of [
      ["blood-claims-🚀", "blood"], ["js-claims-🚁", "js"],
    ] as const) {
      yield* store.create(runId, "{}")
      const claim = firstWriter === "blood"
        ? invoke("claim", runId, { expected, nowMs: Date.now() })
        : yield* store.claim(runId, expected, claimant, Date.now())
      assert.equal(claim._tag, "Claimed")
      const { claimedAtMs } = claim
      const activate = firstWriter === "blood"
        ? yield* store.activate(runId, claimant, claimedAtMs, expected)
        : invoke("activate", runId, { expected, claimedAtMs })
      assert.deepEqual(activate, { _tag: "Activated" })
      const row = yield* store.get(runId)
      assert.equal(row.status, "running")
      assert.deepEqual(row.owner, claimant)
      const facts = yield* journal.entries({ runId: modules.journalEvent.companionRunId("run-store", runId), limit: 10 })
      assert.deepEqual(facts.entries.map(({ eventType, payload, meta }) => ({ eventType, payload, meta })),
        ["claimed", "activated"].map((kind) => ({
          eventType: "flows.consensus." + kind, payload: { runId, owner: claimant, grantedAtMs: claimedAtMs },
          meta: { runId },
        })))
    }
    const runId = "blood-abandons"
    yield* store.create(runId, "{}")
    const claim = yield* store.claim(runId, expected, claimant, Date.now())
    assert.equal(claim._tag, "Claimed")
    assert.deepEqual(invoke("abandon-claim", runId, { claimedAtMs: claim.claimedAtMs }), { _tag: "Abandoned" })
    const resumed = yield* store.claim(runId, expected, claimant, Date.now())
    assert.equal(resumed._tag, "Claimed")
  }).pipe(Effect.provide(runStore)))

  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    const run = "live-owner-🚀"
    const expected = { status: "pending", owner: null, heartbeatAtMs: null } as const
    const owner = { hostId: "fixture-雪", pid: 23, nonce: "fixture-incarnation" }
    yield* store.create(run, "{}")
    const claim = yield* store.claim(run, expected, owner, Date.now())
    assert.equal(claim._tag, "Claimed")
    assert.deepEqual(yield* store.activate(run, owner, claim.claimedAtMs, expected), { _tag: "Activated" })

    const external = Bun.spawn([binary, "runs", "cancel", run, "--state", filename, "--json"], { stdout: "pipe", stderr: "pipe" })
    for (let pulse = 0; pulse < 32; pulse++) {
      assert.deepEqual(yield* store.heartbeat(run, owner, Date.now()), { _tag: "Updated" })
    }
    const outcome = yield* Effect.promise(async () => {
      const [code, output, error] = await Promise.all([
        external.exited, new Response(external.stdout).text(), new Response(external.stderr).text(),
      ])
      assert.equal(code, 0, error)
      return JSON.parse(output)
    })
    assert.equal(outcome._tag, "CancelRequested")
    const active = yield* store.get(run)
    assert.deepEqual(active.owner, owner)
    assert.equal(active.cancelRequestedAtMs, outcome.requestedAtMs)
    const advanced = active.heartbeatAtMs + 1
    for (const verb of ["heartbeat", "reconfirm", "acknowledge-cancel"]) {
      const request = Bun.spawnSync([binary, "runs", verb, run, "--state", filename, "--json"], {
        stdin: Buffer.from(JSON.stringify({ owner, nowMs: verb === "heartbeat" ? advanced : 0 })),
      })
      assert.equal(request.exitCode, 0, request.stderr.toString())
      assert.deepEqual(JSON.parse(request.stdout.toString()), verb === "acknowledge-cancel" ?
        { acknowledged: true } : { _tag: "Updated" })
    }
    const acknowledged = yield* store.acknowledgeCancel(run, owner, Date.now())
    assert.equal(acknowledged, true)
    const after = yield* store.get(run)
    assert.equal(after.heartbeatAtMs, advanced)
    const connection = new Database(filename, { readonly: true })
    try {
      const stored = connection.query<{ cancel_acknowledgement_json: string; heartbeat_at_ms: number }, [string]>(`
        SELECT r.cancel_acknowledgement_json, l.heartbeat_at_ms FROM flows_runs AS r
        JOIN flows_consensus_leases AS l USING (run_id) WHERE r.run_id = ?
      `).get(run)
      assert(stored)
      assert.equal(stored.heartbeat_at_ms, advanced)
      assert.equal(stored.cancel_acknowledgement_json, JSON.stringify({ observedAtMs: 0, owner }))
    } finally {
      connection.close()
    }
    const journal = yield* modules.journal.Journal
    const companion = modules.journalEvent.companionRunId("run-store", run)
    const activated = yield* journal.entries({
      runId: companion, order: "desc", eventTypes: ["flows.consensus.activated"], limit: 1,
    })
    assert.equal(activated.entries.length, 1)
    const replay = Bun.spawnSync([binary, "journal", "entries", run, "--state", filename,
      "--json", "--companion", "run-store", "--order", "desc", "--event-type", "flows.consensus.activated", "--limit", "1"])
    assert.equal(replay.exitCode, 0, replay.stderr.toString())
    assert.deepEqual(JSON.parse(replay.stdout.toString()), JSON.parse(JSON.stringify(activated)))
    const sourceId = "fixture-checkpoint"
    const firstInput = new modules.journalEvent.Input({
      runId: run, sourceId, sourceSeq: 37, eventType: "fixture.before", payload: { fixture: true },
    })
    const first = yield* journal.emitDurable(firstInput, owner)
    const duplicate = yield* journal.emitDurable(firstInput, owner)
    assert.equal(duplicate._tag, "Duplicate")
    const conflict = yield* Effect.flip(journal.emitDurable(new modules.journalEvent.Input({
      runId: run, sourceId, sourceSeq: 37, eventType: "fixture.before", payload: { fixture: false },
    }), owner))
    assert.equal(conflict.code, "idempotency_conflict")
    const before = yield* journal.emitDurable(new modules.journalEvent.Input({
      runId: run, sourceId, sourceSeq: 38, eventType: "fixture.base", payload: 1,
    }), owner)
    assert(before.seq > first.seq + 1)
    const checkpointed = Bun.spawnSync([binary, "journal", "save-checkpoint", run, "--state", filename, "--json"], {
      stdin: Buffer.from(JSON.stringify({ owner, seq: first.seq, state: { cursor: [1, "雪"], token: "fixture-state" } })),
    })
    assert.equal(checkpointed.exitCode, 0, checkpointed.stderr.toString())
    const fromBloodCheckpoint = yield* journal.latestCheckpoint(run)
    assert.equal(fromBloodCheckpoint._tag, "Some")
    assert.deepEqual(JSON.parse(checkpointed.stdout.toString()), JSON.parse(JSON.stringify(fromBloodCheckpoint.value)))
    const saved = yield* journal.checkpoint({ runId: run, seq: before.seq, state: { pending: ["雪", 42] } }, owner)
    assert.equal(saved.seq, before.seq)
    const beforeCompaction = yield* journal.entries({ runId: run, limit: 100 })
    const racingReader = Bun.spawn([binary, "journal", "entries", run, "--state", filename, "--json"], {
      stdout: "pipe", stderr: "pipe",
    })
    const compacted = yield* journal.compact({ runId: run, upTo: saved.seq }, owner)
    assert.equal(compacted.deleted, 1)
    const refusedCheckpoint = Bun.spawnSync([binary, "journal", "save-checkpoint", run, "--state", filename, "--json"], {
      stdin: Buffer.from(JSON.stringify({ owner, seq: saved.seq, state: { changed: true } })),
    })
    assert.equal(refusedCheckpoint.exitCode, 1)
    assert.deepEqual(JSON.parse(refusedCheckpoint.stderr.toString()), { error: "checkpoint_invalid", checkpointSeq: saved.seq })
    const duringCompaction = yield* Effect.promise(async () => {
      const [code, output, error] = await Promise.all([
        racingReader.exited, new Response(racingReader.stdout).text(), new Response(racingReader.stderr).text(),
      ])
      return { code, output, error }
    })
    if (duringCompaction.code === 0) {
      assert.deepEqual(JSON.parse(duringCompaction.output), JSON.parse(JSON.stringify(beforeCompaction)))
    } else {
      assert.equal(duringCompaction.code, 1)
      assert.equal(duringCompaction.output, "")
      assert.deepEqual(JSON.parse(duringCompaction.error), { error: "compacted", checkpointSeq: saved.seq })
    }
    const retired = yield* journal.emitDurable(firstInput, owner)
    assert.equal(retired._tag, "Duplicate")
    const tail = yield* journal.emitDurable(new modules.journalEvent.Input({
      runId: run, sourceId, eventType: "fixture.after", payload: 2,
    }), owner)
    assert.equal(tail.sourceSeq, 39)
    const checkpoint = Bun.spawnSync([binary, "journal", "checkpoint", run, "--state", filename, "--json"])
    assert.equal(checkpoint.exitCode, 0, checkpoint.stderr.toString())
    const latest = yield* journal.latestCheckpoint(run)
    assert.equal(latest._tag, "Some")
    assert.deepEqual(JSON.parse(checkpoint.stdout.toString()), { checkpoint: JSON.parse(JSON.stringify(latest.value)) })
    const lostCursor = Bun.spawnSync([binary, "journal", "entries", run, "--state", filename, "--json"])
    assert.equal(lostCursor.exitCode, 1)
    assert.deepEqual(JSON.parse(lostCursor.stderr.toString()), { error: "compacted", checkpointSeq: saved.seq })
    const resumed = Bun.spawnSync([binary, "journal", "entries", run, "--state", filename, "--json", "--after", String(saved.seq)])
    assert.equal(resumed.exitCode, 0, resumed.stderr.toString())
    const expectedReplay = yield* journal.entries({ runId: run, after: saved.seq, limit: 100 })
    assert.deepEqual(JSON.parse(resumed.stdout.toString()), JSON.parse(JSON.stringify(expectedReplay)))

    const append = (event: {
      sourceId: string
      sourceSeq: number
      eventType: string
      payload: unknown
      meta?: unknown
    }, error?: string) => {
      const request = Bun.spawnSync([binary, "journal", "append", run, "--state", filename, "--json"], {
        stdin: Buffer.from(JSON.stringify({ owner, event })),
      })
      assert.equal(request.exitCode, error ? 1 : 0, request.stderr.toString())
      if (error) {
        assert.equal(request.stdout.toString(), "")
        assert.equal(JSON.parse(request.stderr.toString()).error, error)
        return null
      }
      return JSON.parse(request.stdout.toString())
    }
    const jsEvent = {
      sourceId: "cross-writer-🚀", sourceSeq: 80, eventType: "fixture.js",
      payload: { a: { apiKey: "synthetic-value", 10: 1e21, 2: 1e-7 }, "𐀀": 7, "ﬀ": 5 },
      meta: { action: "fixture", wrapper: { "1": true, "10": false } },
    }
    const fromJs = yield* journal.emitDurable(new modules.journalEvent.Input({ runId: run, ...jsEvent }), owner)
    const changedSecret = { ...jsEvent, payload: { ...jsEvent.payload, a: { ...jsEvent.payload.a, apiKey: "other-synthetic-value" } } }
    const jsDuplicate = { _tag: "Duplicate", seq: fromJs.seq, sourceSeq: 80, status: "committed" }
    assert.deepEqual(append(changedSecret), jsDuplicate)
    append({ ...jsEvent, payload: { a: "different" } }, "idempotency_conflict")

    const bloodEvent = { ...jsEvent, sourceSeq: 81, eventType: "fixture.blood", payload: { value: [1e20, 1e-6, -7] } }
    const fromBlood = append(bloodEvent)
    assert.equal(fromBlood._tag, "Accepted")
    const bloodInput = new modules.journalEvent.Input({ runId: run, ...bloodEvent })
    const bloodDuplicate = { _tag: "Duplicate", seq: fromBlood.seq, sourceSeq: 81, status: "committed" }
    assert.deepEqual(yield* journal.emitDurable(bloodInput, owner), bloodDuplicate)
    const afterBlood = yield* journal.entries({ runId: run, after: fromJs.seq, limit: 100 })
    assert.deepEqual(afterBlood.entries.map((entry) => entry.payload), [bloodEvent.payload])
    const latestEvent = yield* journal.emitDurable(new modules.journalEvent.Input({
      runId: run, sourceId: "checkpoint-peer", eventType: "fixture.last", payload: null,
    }), owner)
    yield* journal.checkpoint({ runId: run, seq: latestEvent.seq, state: { fixture: true } }, owner)
    const compactedInBlood = Bun.spawnSync([binary, "journal", "compact", run, "--state", filename, "--json"], {
      stdin: Buffer.from(JSON.stringify({ owner, upTo: latestEvent.seq })),
    })
    assert.equal(compactedInBlood.exitCode, 0, compactedInBlood.stderr.toString())
    const receipt = JSON.parse(compactedInBlood.stdout.toString())
    assert.equal(receipt.runId, run)
    assert.equal(receipt.checkpointSeq, latestEvent.seq)
    assert.ok(receipt.deleted >= 2)
    assert.deepEqual(yield* journal.compact({ runId: run, upTo: latestEvent.seq }, owner), {
      runId: run, checkpointSeq: latestEvent.seq, deleted: 0,
    })
    const retained = yield* journal.entries({ runId: run, after: latestEvent.seq - 1, limit: 100 })
    assert.deepEqual(retained.entries.map((entry) => entry.seq), [latestEvent.seq])
    assert.deepEqual(append(changedSecret), jsDuplicate)
    assert.deepEqual(yield* journal.emitDurable(bloodInput, owner), bloodDuplicate)

    assert.deepEqual(yield* store.transitionOwned(run, owner, "completed", undefined, { cancelRequested: "absent" }), {
      _tag: "GuardFailed",
    })
    const cancelled = Bun.spawnSync([binary, "runs", "transition-owned", run, "--state", filename, "--json"], {
      stdin: Buffer.from(JSON.stringify({ owner, toStatus: "cancelled", guard: { cancelRequested: "present" } })),
    })
    assert.equal(cancelled.exitCode, 0, cancelled.stderr.toString())
    assert.deepEqual(JSON.parse(cancelled.stdout.toString()), { _tag: "Transitioned" })
    const terminal = yield* store.get(run)
    assert.equal(terminal.status, "cancelled")
    assert.equal(terminal.owner, null)
    const release = yield* journal.entries({ runId: companion, eventTypes: ["flows.consensus.released"], limit: 1 })
    assert.deepEqual(release.entries.map((entry) => entry.payload), [{ runId: run, owner, grantedAtMs: null }])
  }).pipe(Effect.provide(runStore)))
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    const attempts = yield* modules.attempts.AttemptStore
    const journal = yield* modules.journal.Journal
    const runId = "peer-attempt-🚀"
    const owner = { hostId: "attempt-host", pid: 27, nonce: "attempt-incarnation" }
    const expected = { status: "pending", owner: null, heartbeatAtMs: null } as const
    yield* store.create(runId, "{}")
    const claim = yield* store.claim(runId, expected, owner, Date.now())
    assert.equal(claim._tag, "Claimed")
    assert.deepEqual(yield* store.activate(runId, owner, claim.claimedAtMs, expected), { _tag: "Activated" })
    const invoke = (verb: string, id: { stepKeyDigest: string; attempt: number }, request?: object) => {
      const command = Bun.spawnSync([binary, "attempts", verb, runId, "--state", filename, "--json",
        "--step", id.stepKeyDigest, "--attempt", String(id.attempt)], {
        stdin: request ? Buffer.from(JSON.stringify(request)) : undefined,
      })
      assert.equal(command.exitCode, 0, command.stderr.toString())
      return JSON.parse(command.stdout.toString())
    }

    const fromJs = {
      runId, stepKeyDigest: "js-step-雪", attempt: 2, state: "running", startedAtMs: 14,
      meta: { b: ["雪", 1e-7], a: 2 }, checkpoint: null,
    }
    assert.deepEqual(yield* attempts.put(fromJs, owner), { _tag: "Inserted" })
    assert.deepEqual(invoke("put", fromJs, {
      owner, state: fromJs.state, startedAtMs: fromJs.startedAtMs, meta: { a: 2, b: fromJs.meta.b }, checkpoint: null,
    }), { _tag: "ExistingSame" })
    assert.deepEqual(invoke("put", fromJs, {
      owner, state: fromJs.state, startedAtMs: fromJs.startedAtMs, meta: fromJs.meta,
    }), { _tag: "Conflict" })
    assert.deepEqual(invoke("heartbeat", fromJs, { owner, nowMs: 40, checkpoint: { cursor: 3 } }), { _tag: "Updated" })
    assert.deepEqual(yield* attempts.finish({
      runId, stepKeyDigest: fromJs.stepKeyDigest, attempt: fromJs.attempt, state: "failed", finishedAtMs: 50, error: null,
    }, owner), { _tag: "Finished" })
    assert.deepEqual(invoke("get", fromJs).attempt, {
      ...fromJs, state: "failed", heartbeatAtMs: 40, finishedAtMs: 50, checkpoint: { cursor: 3 }, error: null,
    })

    const fromBlood = {
      runId, stepKeyDigest: "blood-step-🚁", attempt: 0, state: "running", startedAtMs: 17, meta: null,
    }
    assert.deepEqual(invoke("put", fromBlood, {
      owner, state: fromBlood.state, startedAtMs: fromBlood.startedAtMs, meta: null,
    }), { _tag: "Inserted" })
    assert.deepEqual(yield* attempts.put(fromBlood, owner), { _tag: "ExistingSame" })
    assert.deepEqual(yield* attempts.heartbeat(runId, fromBlood.stepKeyDigest, 0, owner, 27, null), { _tag: "Updated" })
    assert.deepEqual(invoke("finish", fromBlood, { owner, state: "passed", finishedAtMs: 35, outcome: ["ok"] }), {
      _tag: "Finished",
    })
    assert.deepEqual(yield* attempts.patch(fromBlood, { meta: { emitted: true } }, owner), { _tag: "Patched" })
    const read = yield* attempts.get(fromBlood)
    assert.equal(read._tag, "Some")
    assert.deepEqual(JSON.parse(JSON.stringify(read.value)), {
      ...fromBlood, state: "passed", heartbeatAtMs: 27, finishedAtMs: 35,
      checkpoint: null, outcome: ["ok"], meta: { emitted: true },
    })
    assert(attempts.listRun)
    const jsPage = yield* attempts.listRun(runId, { limit: 1 })
    const nativePage = Bun.spawnSync([binary, "attempts", "list", runId, "--state", filename, "--json", "--limit", "1"])
    assert.equal(nativePage.exitCode, 0, nativePage.stderr.toString())
    assert.deepEqual(JSON.parse(nativePage.stdout.toString()), {
      attempts: JSON.parse(JSON.stringify(jsPage)), hasMore: true,
    })
    const attemptId = { runId, stepKeyDigest: "e".repeat(64), attempt: 1 }
    const admission = { owner, sourceId: "worker-peer-雪", lineageId: "interop-lineage", tier: "sealed",
      cacheKey: "f".repeat(64), keyed: true }
    const admitted = invoke("admit", attemptId, admission)
    assert.equal(admitted._tag, "Started")
    const admittedRow = yield* attempts.get(attemptId)
    assert.equal(admittedRow._tag, "Some")
    assert.equal(admittedRow.value.state, "running")
    assert.deepEqual(JSON.parse(JSON.stringify(admittedRow.value.meta)), { tier: "sealed", admittedBy: owner, keyed: true })
    const reused = yield* journal.emitDurable(new modules.journalEvent.Input({
      runId, sourceId: `${admission.sourceId}:attempt:${attemptId.stepKeyDigest}:1:started`, sourceSeq: 0,
      eventType: "flows.engine.attempt-started", payload: { ...attemptId, tier: admission.tier },
      meta: { lineageId: admission.lineageId, cacheKey: admission.cacheKey },
    }), owner)
    assert.deepEqual(reused, { _tag: "Duplicate", seq: admitted.seq, sourceSeq: 0, status: "committed" })
    const settled = invoke("settle", attemptId, { admission, outcome: { recorded: true } })
    assert.equal(settled._tag, "Settled")
    const terminal = yield* attempts.get(attemptId)
    assert.equal(terminal._tag, "Some")
    assert.equal(terminal.value.state, "succeeded")
    assert.deepEqual(JSON.parse(JSON.stringify(terminal.value.outcome)), { recorded: true })
    const duplicatedSettlement = yield* journal.emitDurable(new modules.journalEvent.Input({
      runId, sourceId: `${admission.sourceId}:attempt:${attemptId.stepKeyDigest}:1:finished`, sourceSeq: 0,
      eventType: "flows.engine.attempt-finished", payload: { ...attemptId, state: "succeeded" },
      meta: { lineageId: admission.lineageId, cacheKey: admission.cacheKey },
    }), owner)
    assert.deepEqual(duplicatedSettlement, { _tag: "Duplicate", seq: settled.seq, sourceSeq: 0, status: "committed" })
    for (const [stepKeyDigest, numbers] of [
      ["fresh-survivor", []], ["gapped-survivor", [2, 3, 9]], ["retained-survivor", [32, 33]],
      ["pruned-survivor", [33, 34]],
    ] as const) {
      for (const attempt of numbers) {
        assert.deepEqual(yield* attempts.put({
          runId, stepKeyDigest, attempt, state: "failed", startedAtMs: 100 + attempt, meta: {},
        }, owner), { _tag: "Inserted" })
      }
      const probed = yield* modules.attemptProbe.probeAttempts(attempts, undefined, runId, stepKeyDigest)
      const survivors = Bun.spawnSync([binary, "attempts", "survivors", runId, "--state", filename, "--json",
        "--step", stepKeyDigest])
      assert.equal(survivors.exitCode, 0, survivors.stderr.toString())
      assert.deepEqual(JSON.parse(survivors.stdout.toString()), {
        survivors: probed._tag === "Some" ? probed.value : null,
      })
    }
  }).pipe(Effect.provide(runStore)))
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    const journal = yield* modules.journal.Journal
    const oldOwner = { hostId: "worker-js-雪", pid: 46, nonce: "fixture-first" }
    const nextOwner = { hostId: "worker-blood-雪", pid: 47, nonce: "fixture-second" }
    const pending = { status: "pending", owner: null, heartbeatAtMs: null } as const
    const evidence = (expectedOwner: typeof oldOwner, checkedAtMs: number) => ({
      expectedOwner, checkedAtMs, kind: "lease-expired" as const,
    })
    const native = (command: string, runId: string, body: object) => {
      const result = Bun.spawnSync([binary, "runs", command, runId, "--state", filename, "--json"],
        { stdin: Buffer.from(JSON.stringify(body)) })
      assert.equal(result.exitCode, 0, result.stderr.toString())
      return JSON.parse(result.stdout.toString())
    }
    const runId = "recover-across-runtimes"
    yield* store.create(runId, "{}")
    assert.deepEqual(native("claim-and-own", runId, { expected: pending, owner: oldOwner, nowMs: 10 }), { _tag: "Activated" })
    const expected = { status: "running", owner: oldOwner, heartbeatAtMs: 10 } as const
    const stolen = yield* store.steal(runId, expected, nextOwner, 40000, evidence(oldOwner, 40000))
    assert.deepEqual(stolen, { _tag: "Claimed", claimedAtMs: 40000 })
    assert.deepEqual(native("recover-claim", runId, {
      staleClaimant: nextOwner, claimedAtMs: 40000, observer: oldOwner, nowMs: 70001,
      evidence: evidence(nextOwner, 70001),
    }), { _tag: "Recovered" })
    const recovered = yield* store.get(runId)
    assert.deepEqual(recovered.owner, oldOwner)
    const claimed = native("steal", runId, { claimant: nextOwner, expected, nowMs: 80000, evidence: evidence(oldOwner, 80000) })
    assert.deepEqual(claimed, { _tag: "Claimed", claimedAtMs: 80000 })
    assert.deepEqual(yield* store.activate(runId, nextOwner, claimed.claimedAtMs, expected), { _tag: "Activated" })
    assert.deepEqual((yield* store.get(runId)).owner, nextOwner)
    const stream = modules.journalEvent.companionRunId("run-store", runId)
    const transfers = yield* journal.entries({ runId: stream, limit: 20 })
    assert.deepEqual(transfers.entries.map((entry) => entry.eventType), [
      "flows.consensus.claimed", "flows.consensus.activated", "flows.consensus.stolen",
      "flows.consensus.expired", "flows.consensus.stolen", "flows.consensus.activated",
    ])

    const directRun = "claim-and-own-across-runtimes"
    yield* store.create(directRun, "{}")
    const parked = native("claim", directRun, { claimant: oldOwner, expected: pending, nowMs: 51 })
    assert.deepEqual(parked, { _tag: "Claimed", claimedAtMs: 51 })
    assert.deepEqual(yield* store.recoverClaim(
      directRun, oldOwner, 51, nextOwner, 31000, evidence(oldOwner, 31000),
    ), { _tag: "Recovered" })
    assert.deepEqual(yield* store.claimAndOwn(directRun, pending, oldOwner, 32000), { _tag: "Activated" })
    const directExpected = { status: "running", owner: oldOwner, heartbeatAtMs: 32000 }
    assert.deepEqual(native("claim-and-own", directRun, {
      expected: directExpected, owner: nextOwner, nowMs: 64000, evidence: evidence(oldOwner, 64000),
    }), { _tag: "Activated" })
    assert.deepEqual((yield* store.get(directRun)).owner, nextOwner)
  }).pipe(Effect.provide(runStore)))
  const workflowId = "build-summary-blood"
  const definition = { name: "InteropSummary", steps: [
    { node: { id: "count", kind: "step", priority: 0, dependsOn: [] }, action: "count-lines", input: "test\npackage" },
    { node: { id: "summary", kind: "step", priority: 0, dependsOn: ["count"] }, action: "summarize" },
  ] }
  const observations = mkdtempSync(join(scratch, "workflow-"))
  const submitted = Bun.spawnSync([binary, "workflow-submit", filename, observations], {
    stdin: Buffer.from(JSON.stringify({ runId: workflowId, definition })),
  })
  assert.equal(submitted.exitCode, 0, submitted.stderr.toString())
  const admission = JSON.parse(submitted.stdout.toString())
  assert.equal(admission.status, "pending")
  const creation = await Effect.runPromise(Effect.gen(function*() {
    const runs = yield* modules.runs.RunStore
    const journal = yield* modules.journal.Journal
    const row = yield* runs.get(workflowId)
    assert.equal(row.status, "pending")
    assert.equal(row.owner, null)
    assert.equal(row.claim, null)
    const stored = JSON.parse(row.stateJson)
    assert.equal(stored.bloodWorkflow, admission.workflowKey)
    assert.equal(stored.flowName, definition.name)
    // The created decision must already be visible before the worker starts.
    const events = yield* journal.entries({ runId: workflowId, limit: 10 })
    assert.deepEqual(events.entries.map((entry) => entry.eventType), ["flows.engine.run-decision"])
    const first = events.entries[0]!
    assert.deepEqual(first.payload, { decision: "created", status: "pending", state: stored })
    // Time-travel frames address the producer's explicit journal lineage.
    const lineageId = (first.meta as { lineageId?: unknown } | null)?.lineageId
    assert(typeof lineageId === "string" && lineageId.length > 0)
    return first
  }).pipe(Effect.provide(runStore)))

  const summary = Bun.spawnSync([binary, "workflow-example", filename, observations], {
    stdin: Buffer.from(JSON.stringify({ runId: workflowId, hostId: "interop-workflow" })),
  })
  assert.equal(summary.exitCode, 0, summary.stderr.toString())
  const result = JSON.parse(summary.stdout.toString())
  assert.deepEqual(result, { status: "completed", outputs: [
    { id: "count", value: 2 }, { id: "summary", value: [{ id: "count", value: 2 }] },
  ] })
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* modules.runs.RunStore
    const attempts = yield* modules.attempts.AttemptStore
    const journal = yield* modules.journal.Journal
    const row = yield* store.get(workflowId)
    assert.equal(row.status, "completed")
    assert.deepEqual(JSON.parse(row.stateJson).result, result)
    const events = yield* journal.entries({ runId: workflowId, limit: 10 })
    assert.deepEqual(events.entries.map((entry) => entry.eventType), [
      "flows.engine.run-decision",
      "flows.engine.attempt-started", "flows.engine.attempt-finished",
      "flows.engine.attempt-started", "flows.engine.attempt-finished",
      "flows.engine.run-decision",
    ])
    assert.deepEqual(events.entries[0], creation)
    assert.deepEqual(events.entries[5]!.payload, {
      decision: "transitioned", status: "completed", state: JSON.parse(row.stateJson),
    })
    events.entries.forEach((event, index) => {
      assert.equal(event.runId, workflowId)
      assert.equal(event.seq, index)
      assert.deepEqual(event.meta, creation.meta)
    })
    for (const [output, finished] of [2, 4].entries()) {
      const { stepKeyDigest } = events.entries[finished]!.payload as { stepKeyDigest: string }
      const key = { runId: workflowId, stepKeyDigest, attempt: 1 }
      assert.deepEqual(events.entries[finished - 1]!.payload, { ...key, tier: "compensable" })
      assert.deepEqual(events.entries[finished]!.payload, { ...key, state: "succeeded" })
      const attempt = yield* attempts.get(key)
      assert.equal(attempt._tag, "Some")
      assert.equal(attempt.value.state, "succeeded")
      assert.deepEqual(JSON.parse(JSON.stringify(attempt.value.outcome)), result.outputs[output].value)
    }
  }).pipe(Effect.provide(runStore)))
  console.log("Pinned Smithers migrations, ownership recovery, journal, step attempts, workflow admission, and results interoperated with Blood.")
} finally {
  rmSync(scratch, { recursive: true })
}
