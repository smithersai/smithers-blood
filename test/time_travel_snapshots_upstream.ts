// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { Database } from "bun:sqlite"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "time-travel/package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Compose = await import(join(flows, "database/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(join(flows, "database/src/DurableWriter.ts"))
const Travel = await import(join(flows, "time-travel/src/Migrations.ts"))
const SqlStore = await import(join(flows, "time-travel/src/SqlTimeTravelStore.ts"))
const Recovery = await import(join(flows, "time-travel/src/internal/Recovery.ts"))
const RunStore = await import(join(flows, "run-store/src/RunStore.ts"))
const SqlJournal = await import(join(flows, "journal/src/SqlJournal.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-travel-upstream-"))

function native(path: string, args: string[], input?: unknown) {
  const result = Bun.spawnSync([binary, ...args, "--state", path, "--json", ...(args[0] === "database" ? ["--time-travel"] : [])], {
    stdin: input === undefined ? undefined : Buffer.from(JSON.stringify(input)),
  })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.equal(result.stderr.toString(), "")
  return JSON.parse(result.stdout.toString())
}

const database = (filename: string) => BunDatabase.layer({ filename, settings: {} })
const prior = Travel.sets.map(set => set.namespace === "time-travel"
  ? {...set, migrations: Object.fromEntries(Object.entries(set.migrations).filter(([key]) => key.startsWith("0001_")))}
  : set)
const migrate = (path: string, sets = Travel.sets) =>
  Effect.runPromise(Compose.run(sets).pipe(Effect.provide(database(path))))
const seed = 79801
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 12
}

function legacyRows(path: string) {
  using db = new Database(path)
  db.run(`INSERT INTO flows_time_travel_archive
    VALUES ('prior',9,'archived','source',0,1,'event','{"legacy":true}','{}',20)`)
  db.run(`INSERT INTO flows_time_travel_archive
    VALUES ('no-tail',7,'archived-2','source',0,1,'event','"yes"','{}',20)`)
  db.run(`INSERT INTO flows_journal_events
    (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
    VALUES ('prior',3,'kept','source',0,1,'event','null','{}')`)
}

function inspect(path: string) {
  using db = new Database(path)
  return {
    ddl: db.query("SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY name").all()
      .map(({name, sql}) => [name, sql.replace(/\s+/g, " ").trim()]),
    ledger: db.query("SELECT migration_id,name FROM flows_migrations ORDER BY migration_id").all(),
    archive: db.query("SELECT * FROM flows_time_travel_archive ORDER BY run_id,generation,seq").all(),
    generations: db.query("SELECT * FROM flows_journal_generations ORDER BY run_id").all(),
  }
}

try {
  const js = join(scratch, "upgraded-js.sqlite")
  const blood = join(scratch, "upgraded-blood.sqlite")
  await migrate(js, prior)
  await migrate(blood, prior)
  legacyRows(js)
  legacyRows(blood)
  const expected = await migrate(js)
  assert.deepEqual(native(blood, ["database", "migrate"]), expected.map(([id, name]) => ({id, name})))
  assert.deepEqual(inspect(blood), inspect(js))
  assert.deepEqual(await migrate(blood), [])

  const store = <A>(effect: (store: Awaited<ReturnType<typeof openStore>>) => Effect.Effect<A, unknown>) =>
    Effect.runPromise(Effect.flatMap(SqlStore.make, effect).pipe(
      Effect.provide(DurableWriter.layer()), Effect.provide(database(blood)),
    ))
  const openStore = () => Effect.runPromise(SqlStore.make.pipe(
    Effect.provide(DurableWriter.layer()), Effect.provide(database(blood)),
  ))
  const anchors = Array.from({length: 64}, (_, i) => ({
    runId: i % 5 === 0 ? "other" : "travel",
    frame: {lineageId: ["main", "雪", "🚀"][sample() % 3], seq: sample() % 21},
    changeId: `change-${i}`,
    ...(i % 2 ? {operationId: `operation-${i}`} : {}),
    ...(i % 3 ? {planDigest: `plan-${i}`} : {}),
  }))
  await store(store => store.recordSnapshots(anchors.slice(0, 32)))
  assert.equal(native(blood, ["time-travel", "record-snapshots"], anchors.slice(32)), 32)
  const queries = await store(store => Effect.gen(function*() {
    const expected = []
    for (let index = 0; index < 48; index++) {
      const runId = index % 3 ? "travel" : "other"
      const frame = {lineageId: ["main", "雪", "🚀", "missing"][index % 4], seq: sample() % 24}
      expected.push({query: {runId, frame}, answer: (yield* store.snapshotAt(runId, frame)) ?? null})
    }
    return expected
  }))
  for (const {query, answer} of queries) {
    assert.deepEqual(native(blood, ["time-travel", "snapshot-at"], query), answer)
  }
  for (const runId of ["travel", "other", "missing"]) {
    assert.deepEqual(native(blood, ["time-travel", "snapshots"], {runId}),
      await store(store => store.latestSnapshots(runId)))
  }
  {
    using sql = new Database(blood)
    const edge = sql.query("INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached) VALUES (?,?,?,?,?)")
    edge.run("root", 4, "before", "fork", 1)
    edge.run("root", 6, "fork-detached", "fork", 0)
    edge.run("root", 5, "fork-child", "fork", 1)
    edge.run("root", 5, "fork-child-second", "fork", 1)
    edge.run("fork-detached", 0, "hidden", "child", 1)
    const event = sql.query(`INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'source',?,0,?,?,'{}')`)
    const spawn = (parent: string, seq: number, child: string, claimed = parent, attached = true) =>
      event.run(parent, seq, `${parent}:${seq}`, seq, "flows.time-travel.effect-boundary",
        JSON.stringify({effect: {kind: "flows/engine-store/child-spawn", runId: claimed, status: "succeeded", output: {childRunId: child, attached}}}))
    spawn("root", 7, "fork-child")
    spawn("root", 8, "live")
    spawn("root", 9, "spoof", "other")
    event.run("root", 10, "continued", 10, "flows.engine.run-decision", JSON.stringify({decision: "handed-off", nextExecutionId: "handoff"}))
    event.run("root", 11, "fork:copied", 11, "flows.engine.run-decision", JSON.stringify({decision: "handed-off", nextExecutionId: "copied-handoff"}))
    spawn("live", 0, "grandchild")
    spawn("live", 1, "root")
    spawn("grandchild", 0, "live")
    spawn("grandchild", 1, "detached-grandchild", "grandchild", false)
  }
  for (const runId of ["root", "live", "fork-detached", "missing"]) {
    for (const seq of [0, 4, 5, 7, 9, 12]) {
      const frame = {lineageId: "source", seq}
      assert.deepEqual(native(blood, ["time-travel", "descendants"], {runId, frame}),
        await store(store => store.descendants(runId, frame)))
    }
  }
  const root = "blood-child-parent"
  const result = Bun.spawnSync([binary, "workflow-example", blood, scratch], {
    stdin: Buffer.from(JSON.stringify({runId: root, hostId: "travel-interop", definition: {
      name: "TravelParent", steps: [
        {node: {id: "begin", kind: "step", dependsOn: [], priority: 0}, action: "echo-input", input: true},
        {node: {id: "child", kind: "step", dependsOn: ["begin"], priority: 0}, action: "system/child",
          input: {payload: null, definition: {name: "TravelChild", steps: []}}},
      ],
    }})),
  })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  const parked = JSON.parse(result.stdout.toString())
  assert.equal(parked.status, "suspended")
  const frame = {lineageId: "blood-lineage", seq: 0}
  const actual = await store(store => store.descendants(root, frame))
  assert.deepEqual(actual, native(blood, ["time-travel", "descendants"], {runId: root, frame}))
  assert.deepEqual(actual.detached.map(edge => edge.childRunId), [parked.waitingToken])
  assert.deepEqual(actual.attached, [])
  for (const runId of [root, parked.waitingToken]) {
    const frame = {lineageId: runId, seq: 0}
    const encoded = await store(store => store.stateAt(runId, frame))
    assert.equal(typeof encoded, "string")
    assert.deepEqual(native(blood, ["time-travel", "state-at"], {runId, frame}), {state: JSON.parse(encoded)})
  }
  {
    using sql = new Database(blood)
    sql.run("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES ('fork-attempt','pending',0,'{}')")
    sql.run("INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached) VALUES ('before-attempt',1,'fork-attempt','fork',0)")
    const event = sql.query(`INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'seed',?,0,?,?,?)`)
    for (const runId of ["plain-attempt", "fork-attempt"]) {
      for (let seq = 0; seq < 48; seq++) {
        const lineageId = ["a", "b", null][sample() % 3]
        const eventType = sample() % 3 ? "flows.engine.attempt-started" : "flows.engine.attempt-succeeded"
        event.run(runId, seq, `${runId}:${seq}`, seq, eventType,
          JSON.stringify({stepKeyDigest: `key:${sample() % 12}`, attempt: sample() % 4, tier: "sealed"}),
          JSON.stringify(lineageId === null ? {} : {lineageId}))
      }
    }
  }
  for (const runId of ["plain-attempt", "fork-attempt", "missing"]) {
    for (const lineageId of ["a", "b", "missing"]) {
      for (const seq of [0, 10, 30, 49]) {
        const frame = {lineageId, seq}
        assert.deepEqual(native(blood, ["time-travel", "attempts-at"], {runId, frame}),
          await store(store => store.attemptsAt(runId, frame)))
      }
    }
  }
  for (const [runId, seq] of [["prior", 9], ["no-tail", 7], ["prior", 10]] as const) {
    for (const generation of [undefined, 0, 1, 2]) {
      assert.equal(native(blood, ["time-travel", "archived-at"], {runId, seq, generation}),
        await store(store => store.archivedAt(runId, seq, generation)))
    }
  }
  const forkFrame = {lineageId: "lineage", seq: 42}
  const parentId = "reserved:雪"
  const jsReservation = await store(store => store.nextForkId(parentId, forkFrame))
  assert.equal(jsReservation, `${parentId}:fork:42:1`)
  const nativeReservation = native(blood, ["time-travel", "reserve-fork"], {runId: parentId, frame: forkFrame})
  assert.equal(nativeReservation, `${parentId}:fork:42:2`)
  {
    using sql = new Database(blood)
    sql.query("UPDATE flows_time_travel_fork_intents SET reserved_at_ms=100,reclaimed_at_ms=9007199254740989 WHERE parent_run_id=?")
      .run(parentId)
  }
  const early = native(blood, ["time-travel", "abandon-forks"], {staleBeforeMs: 0})
  assert.deepEqual(early.map(intent => intent.childRunId), [jsReservation, nativeReservation])
  assert.deepEqual(early.map(intent => intent.reclaimedAtMs), [9007199254740990, 9007199254740990])
  const claimed = await store(store => store.abandonForkIntents(0))
  assert.deepEqual(claimed.map(intent => intent.childRunId), [jsReservation, nativeReservation])
  assert.deepEqual(claimed.map(intent => intent.reclaimedAtMs), [9007199254740991, 9007199254740991])
  assert.equal(native(blood, ["time-travel", "forget-fork"], {childRunId: jsReservation, reclaimedAtMs: early[0].reclaimedAtMs}), false)
  assert.equal(native(blood, ["time-travel", "forget-fork"], {childRunId: jsReservation, reclaimedAtMs: claimed[0].reclaimedAtMs}), true)
  await store(store => store.forgetForkIntent(nativeReservation, claimed[1].reclaimedAtMs))
  assert.deepEqual(native(blood, ["time-travel", "abandon-forks"], {staleBeforeMs: 0}), [])
  assert.equal(await store(store => store.nextForkId(parentId, forkFrame)), `${parentId}:fork:42:3`)
  const runState = (i: number) => ({
    version: 1, flowName: "source-雪", payload: {input: i}, parentExecutionId: "old-parent",
    result: [i, null], maxRounds: 1, onParentExit: "detach",
    capabilityCeilings: [[{action: "fs:read", resource: "📂", private: true}]],
    retryFrom: {source: "origin", boundaries: ["before"], private: true},
    failure: {tag: "test", message: "detail", attempts: 1.25, retryable: false, private: true},
    failureSites: [null, {executionId: "old-parent", attempts: 1, private: true}],
    cancellation: {interruptedAtMs: 1.75, private: true}, private: true,
  })
  {
    using sql = new Database(blood)
    const edge = sql.query("INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached) VALUES ('origin',5,?,?,1)")
    const runRow = sql.query("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'pending',0,?)")
    const event = sql.query(`INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'state-seed',?,0,?,?,?)`)
    for (const runId of ["original-state", "inherited-state", "legacy-state", "child-state"]) {
      const current = {version: 1, flowName: "fork-current", payload: {fixed: true},
        ...(runId !== "legacy-state" ? {forkKeyRunIds: ["main-origin", "ext"]} : {}),
        ...(runId === "inherited-state" ? {parentExecutionId: "current-parent"} : {})}
      if (runId !== "original-state") {
        runRow.run(runId, JSON.stringify(current))
        edge.run(runId, runId === "child-state" ? "child" : "fork")
      }
      for (let seq = 1; seq < 22; seq++) {
        const lineageId = ["a", "b", null][sample() % 3]
        const body = seq % 4 === 0 ? {} : {
          state: runId === "original-state" && seq % 3 === 0 ? null : runState(seq),
        }
        const kind = seq % 5 === 0 ? "unrelated" : "flows.engine.run-decision"
        event.run(runId, seq, `${runId}:${seq}`, seq, kind, JSON.stringify(body),
          JSON.stringify(lineageId === null ? {} : {lineageId}))
      }
    }
  }
  for (const runId of ["original-state", "inherited-state", "legacy-state", "child-state", "missing"]) {
    for (const seq of [0, 1, 6, 12, 20]) {
      for (const lineageId of ["a", "b", "missing"]) {
        const frame = {lineageId, seq}
        const encoded = await store(store => store.stateAt(runId, frame))
        assert.deepEqual(native(blood, ["time-travel", "state-at"], {runId, frame}),
          encoded === undefined ? {} : {state: JSON.parse(encoded)})
      }
    }
  }
  const forkParent = "root-fork-diff"
  {
    using sql = new Database(blood)
    sql.query("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'completed',0,?)")
      .run(forkParent, JSON.stringify({...runState(200), forkKeyRunIds: ["old-origin"]}))
    const events = sql.query(`INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'fork-test',?,0,?,?,?)`)
    const attempts = sql.query(`INSERT INTO flows_attempts
      (run_id,step_key_digest,attempt,state,started_at_ms,finished_at_ms,outcome_json,meta_json)
      VALUES (?,?,?,'succeeded',0,0,?,'{}')`)
    const anchors = sql.query(`INSERT INTO flows_time_travel_snapshots (run_id,lineage_id,seq,change_id,operation_id)
      VALUES (?,'lineage',?,?,'operation')`)
    for (let seq = 1; seq <= 16; seq++) {
      let kind = "flows.engine.run-decision"
      let body: unknown = {state: runState(seq)}
      if (seq % 2 === 0) {
        const stepKeyDigest = `attempt:${seq}`
        kind = "flows.engine.attempt-finished"
        body = {stepKeyDigest, attempt: seq, state: "succeeded"}
        attempts.run(forkParent, stepKeyDigest, seq, JSON.stringify({value: seq}))
      }
      events.run(forkParent, seq, `event:${seq}`, seq, kind, JSON.stringify(body), JSON.stringify({lineageId: "lineage"}))
      anchors.run(forkParent, seq, `change:${seq}`)
    }
  }
  const receipts = (child: string) => {
    using sql = new Database(blood)
    const one = sql.query("SELECT status,parent_run_id,round_ordinal,state_json FROM flows_runs WHERE run_id=?").get(child)
    const events = sql.query(`SELECT seq,event_id,source_id,source_seq,event_type,payload_json,meta_json
      FROM flows_journal_events WHERE run_id=? ORDER BY seq`).all(child)
      .map(row => {
        const payload = JSON.parse(row.payload_json)
        if (row.event_type === "flows.time-travel.fork-created" && payload.childRunId === child) payload.childRunId = "<child>"
        return {...row, event_id: row.event_id.replace(`fork:${child}:`, "fork:<child>:"), payload_json: payload}
      })
    return {
      run: {...one, state_json: JSON.parse(one.state_json)},
      attempts: sql.query("SELECT step_key_digest,attempt,state,outcome_json FROM flows_attempts WHERE run_id=? ORDER BY attempt")
        .all(child).map(row => ({...row, outcome_json: JSON.parse(row.outcome_json)})),
      anchors: sql.query("SELECT lineage_id,seq,change_id,operation_id FROM flows_time_travel_snapshots WHERE run_id=? ORDER BY seq")
        .all(child),
      events,
    }
  }
  for (const seq of [0, 1, 2, 5, 8, 12, 15, 16]) {
    const frame = {lineageId: "lineage", seq}
    const override = seq >= 2 ? {stepKeyDigest: "attempt:2", result: {replacement: seq}} : undefined
    const rebinding = seq % 2 ? {payload: null} : undefined
    const left = `fork-blood:${seq}`
    const right = `fork-js:${seq}`
    const committed = native(blood, ["time-travel", "create-root-fork"],
      {runId: forkParent, frame, childRunId: left, override, rebinding})
    const expected = await store(store => store.createFork(forkParent, frame, right, override, rebinding))
    assert.deepEqual(committed, {...expected, runId: left, edge: {...expected.edge, childRunId: left}})
    assert.deepEqual(receipts(left), receipts(right))
  }
  const carryParent = "carry-diff-parent"
  const carrySource = "carry-diff-source"
  {
    using sql = new Database(blood)
    const run = sql.query("INSERT INTO flows_runs (run_id,status,parent_run_id,created_at_ms,state_json) VALUES (?,'completed',?,0,?)")
    run.run(carryParent, null, JSON.stringify(runState(16)))
    run.run(carrySource, carryParent, JSON.stringify(runState(19)))
    sql.query(`INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
      VALUES (?,2,?,'child',1)`).run(carryParent, carrySource)
    const fact = sql.query(`INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'carry-test',?,0,?,?,?)`)
    const record = (runId: string, seq: number, kind: string, body: unknown, lineageId?: string) =>
      fact.run(runId, seq, `${runId}:${seq}`, seq, kind, JSON.stringify(body), JSON.stringify({lineageId}))
    record(carryParent, 2, "example", {}, carryParent)
    record(carrySource, 0, "flows.engine.run-decision", {state: runState(1)}, carrySource)
    for (const [seq, key] of [[1, "edit"], [2, "later"], [4, "future"]] as const) {
      sql.query(`INSERT INTO flows_attempts
        (run_id,step_key_digest,attempt,state,started_at_ms,finished_at_ms,outcome_json,meta_json)
        VALUES (?,?,0,'succeeded',0,0,?,'{}')`).run(carrySource, key, JSON.stringify({seq}))
      record(carrySource, seq, "flows.engine.attempt-finished",
        {stepKeyDigest: key, attempt: 0, state: "succeeded"}, seq === 2 ? undefined : carrySource)
      sql.query("INSERT INTO flows_time_travel_snapshots (run_id,lineage_id,seq,change_id) VALUES (?,?,?,?)")
        .run(carrySource, carrySource, seq, `carried-anchor:${seq}`)
    }
    record(carrySource, 3, "flows.engine.deferred-completed", {}, carrySource)
  }
  for (const edit of [false, true]) {
    const parentFor = (runtime: string) => `carry-root:${runtime}:${edit}`
    const childFor = (runtime: string) => `carry-child:${runtime}:${edit}`
    const childrenFor = (runtime: string) => [{from: carrySource, to: childFor(runtime), payload: null}]
    const frame = {lineageId: carryParent, seq: 2}
    const override = edit ? {stepKeyDigest: "edit", result: {edited: true}} : undefined
    const committed = native(blood, ["time-travel", "create-fork"], {
      runId: carryParent, frame, childRunId: parentFor("blood"), override, rebinding: {children: childrenFor("blood")},
    })
    const expected = await store(store => store.createFork(
      carryParent, frame, parentFor("js"), override, {children: childrenFor("js")}))
    assert.deepEqual(committed, {...expected, runId: parentFor("blood"), edge: {...expected.edge, childRunId: parentFor("blood")}})
    assert.deepEqual(receipts(parentFor("blood")), receipts(parentFor("js")))
    const childReceipts = (runtime: string) => {
      const child = receipts(childFor(runtime))
      return JSON.parse(JSON.stringify(child, (_key, value) => value === parentFor(runtime) ? "<root>" : value))
    }
    assert.deepEqual(childReceipts("blood"), childReceipts("js"))
  }
  const waiting = {waiting_reason: "deferred", waiting_wake_at_ms: 42, waiting_token: "old", waiting_request: '{"kept":null}'}
  const auditFrame = {lineageId: "audit-lineage", seq: 6}
  const jsAudit = {id: "audit-from-js", runId: "audit-js-run", frame: auditFrame, status: "in_progress" as const,
    rateLimit: {allowed: true}}
  const bloodAudit = {id: "audit-from-blood", runId: "audit-blood-run", frame: auditFrame,
    status: "in_progress" as const, detail: null}
  {
    using sql = new Database(blood)
    const run = sql.query(`INSERT INTO flows_runs
      (run_id,status,created_at_ms,state_json,waiting_reason,waiting_wake_at_ms,waiting_token,waiting_request)
      VALUES (?,'pending',0,'{}',?,?,?,?)`)
    for (const id of [jsAudit.runId, bloodAudit.runId]) run.run(id, ...Object.values(waiting))
  }
  await store(store => store.writeAudit(jsAudit))
  assert.equal(native(blood, ["time-travel", "write-audit"], bloodAudit), true)
  const pending = await store(store => store.pendingAudits())
  const json = value => JSON.parse(JSON.stringify(value))
  const byId = (a, b) => a.id.localeCompare(b.id)
  assert.deepEqual(native(blood, ["time-travel", "pending-audits"]).sort(byId), json(pending).sort(byId))
  function auditWait(id: string) {
    using sql = new Database(blood)
    return sql.query("SELECT waiting_reason,waiting_wake_at_ms,waiting_token,waiting_request FROM flows_runs WHERE run_id=?").get(id)
  }
  for (const audit of [jsAudit, bloodAudit]) {
    const held = auditWait(audit.runId)
    assert.equal(held.waiting_token, `time-travel:${audit.id}`)
    assert.deepEqual(JSON.parse(held.waiting_request), waiting)
  }
  assert.equal(native(blood, ["time-travel", "update-audit"], {id: jsAudit.id, patch: {status: "failed", detail: null}}), true)
  await store(store => store.updateAudit(bloodAudit.id, {status: "completed", rateLimit: null}))
  assert.deepEqual(auditWait(jsAudit.runId), waiting)
  assert.deepEqual(auditWait(bloodAudit.runId), Object.fromEntries(Object.keys(waiting).map(key => [key, null])))
  assert.deepEqual(await store(store => store.pendingAudits()), [])
  assert.deepEqual(native(blood, ["time-travel", "pending-audits"]), [])
  const receipt = {id: "receipt-js", auditId: jsAudit.id, effectId: "old-effect", receipt: {opaque: [true, null]}}
  await store(store => store.recordReceipt(receipt))
  assert.equal(native(blood, ["time-travel", "record-receipt"], {...receipt, id: "receipt-blood", auditId: bloodAudit.id}), true)
  {
    using sql = new Database(blood)
    const values = sql.query("SELECT receipt_json FROM flows_time_travel_receipts WHERE id IN ('receipt-js','receipt-blood') ORDER BY id").all()
    assert.deepEqual(values.map(value => JSON.parse(value.receipt_json)), [receipt.receipt, receipt.receipt])
  }
  const truncationRun = "rewind-differential"
  const archivedChild = "rewind-differential-child"
  const truncationOwner = {hostId: "rewind-owner", pid: 91, nonce: "root-fence"}
  for (const path of [js, blood]) {
    using sql = new Database(path)
    sql.query(`INSERT INTO flows_runs
      (run_id,status,created_at_ms,state_json,owner_host_id,owner_pid,owner_nonce,heartbeat_at_ms)
      VALUES (?,'running',0,?,?,?,?,2)`).run(truncationRun, JSON.stringify({...runState(20), payload: "later"}),
        truncationOwner.hostId, truncationOwner.pid, truncationOwner.nonce)
    sql.query("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'completed',0,?)")
      .run(archivedChild, JSON.stringify(runState(20)))
    sql.query(`INSERT INTO flows_time_travel_edges (parent_run_id,parent_seq,child_run_id,kind,attached)
      VALUES (?,6,?,'child',1)`).run(truncationRun, archivedChild)
    const event = sql.query(`INSERT INTO flows_journal_events
      (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
      VALUES (?,?,?,'rewind-test',?,0,?,?,?)`)
    const own = JSON.stringify({lineageId: "rewind-lineage"})
    const fact = (run: string, seq: number, kind: string, body: unknown) =>
      event.run(run, seq, `${run}:${seq}`, seq, kind, JSON.stringify(body), own)
    fact(truncationRun, 1, "flows.engine.run-decision", {state: runState(1)})
    fact(truncationRun, 2, "flows.engine.attempt-started", {stepKeyDigest: "attempt", attempt: 0})
    fact(truncationRun, 3, "flows.time-travel.effect-boundary",
      {effect: {id: `${truncationRun}:attempt:0`, status: "succeeded", runId: truncationRun}})
    fact(truncationRun, 4, "snapshot-event", {})
    fact(truncationRun, 5, "flows.engine.attempt-finished", {stepKeyDigest: "attempt", attempt: 0})
    fact(truncationRun, 6, "child-started", {})
    fact(archivedChild, 1, "flows.engine.run-decision", {state: runState(2)})
    sql.query(`INSERT INTO flows_attempts
      (run_id,step_key_digest,attempt,state,started_at_ms,finished_at_ms,outcome_json,meta_json)
      VALUES (?,'attempt',0,'succeeded',0,9,'{"kept":true}','{}')`).run(truncationRun)
    sql.query("INSERT INTO flows_time_travel_snapshots (run_id,lineage_id,seq,change_id) VALUES (?,'rewind-lineage',6,'future')")
      .run(truncationRun)
  }
  const expectedTruncation = (frame, receipts) => Effect.runPromise(Effect.flatMap(SqlStore.make,
    store => store.archiveAndTruncate(truncationRun, frame, receipts, truncationOwner)).pipe(
    Effect.provide(DurableWriter.layer()), Effect.provide(database(js)),
  ))
  const currentRewind = (path: string) => {
    using sql = new Database(path)
    const rows = (table: string, columns: string, order: string) =>
      sql.query(`SELECT ${columns} FROM ${table} WHERE run_id IN (?,?) ORDER BY ${order}`).all(truncationRun, archivedChild)
    return {
      journal: rows("flows_journal_events", "*", "run_id,seq"),
      archive: rows("flows_time_travel_archive", "run_id,generation,seq,event_id,payload_json,meta_json", "run_id,generation,seq"),
      generation: rows("flows_journal_generations", "*", "run_id"),
      attempts: rows("flows_attempts", "*", "run_id,step_key_digest,attempt"),
      runs: rows("flows_runs", "run_id,state_json", "run_id").map(row => ({...row, state_json: JSON.parse(row.state_json)})),
      anchors: rows("flows_time_travel_snapshots", "*", "run_id,seq"),
    }
  }
  for (const seq of [4, 2]) {
    const frame = {lineageId: "rewind-lineage", seq}
    const receipts = [{id: `rewind:${seq}`, auditId: "rewind-diff", effectId: `attempt:${seq}`, receipt: {fixture: seq}}]
    const answer = native(blood, ["time-travel", "archive-and-truncate"],
      {runId: truncationRun, frame, owner: truncationOwner, receipts})
    assert.deepEqual(answer, await expectedTruncation(frame, receipts))
    assert.deepEqual(currentRewind(blood), currentRewind(js))
  }
  const recoveryCases = [
    {id: "recover-generation-0", archived: 0, generation: 0, expected: "completed"},
    {id: "recover-generation-1", archived: 0, generation: 1, expected: "rolled_back"},
    {id: "recover-legacy", archived: 0, generation: undefined, expected: "completed"},
    {id: "recover-no-suffix", archived: undefined, generation: undefined, expected: "rolled_back"},
  ]
  for (const path of [js, blood]) {
    using sql = new Database(path)
    for (const item of recoveryCases) {
      const runId = `${item.id}:terminal`
      const detail = {version: 1, phase: "compensated", originalStatus: "suspended", suffixCount: 1,
        suffixTailSeq: 7, generation: item.generation, warnings: [], cancelledChildren: []}
      sql.query("INSERT INTO flows_runs (run_id,status,created_at_ms,state_json) VALUES (?,'completed',0,?)")
        .run(runId, JSON.stringify(runState(1)))
      sql.query(`INSERT INTO flows_time_travel_audits (id,run_id,lineage_id,seq,status,detail_json)
        VALUES (?,?,'lineage',3,'in_progress',?)`).run(item.id, runId, JSON.stringify(detail))
      if (item.archived !== undefined) sql.query(`INSERT INTO flows_time_travel_archive
        (run_id,generation,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json,archived_at_ms)
        VALUES (?,?,7,?,'seed',0,0,'example','null','{}',8)`).run(runId, item.archived, `${item.id}:archived`)
    }
  }
  const recoveredByJs = await Effect.runPromise(Recovery.recover({
    owner: {hostId: "interop", pid: 39, nonce: "recovery-fixture"},
    livenessEvidence: () => Effect.succeed(undefined),
  }).pipe(Effect.provide(SqlStore.layer), Effect.provide(RunStore.layer),
    Effect.provide(SqlJournal.layer({capacity: 16, overflow: "reject"})),
    Effect.provide(DurableWriter.layer()), Effect.provide(database(js))))
  const jsClassification = new Map(recoveredByJs.map(row => [
    row.auditId, row._tag === "Completed" ? "completed" : row._tag === "RolledBack" ? "rolled_back" : row._tag,
  ]))
  for (const item of recoveryCases) {
    assert.equal(jsClassification.get(item.id), item.expected)
    assert.deepEqual(native(blood, ["time-travel", "recover-terminal"], {id: item.id}),
      {auditId: item.id, outcome: item.expected})
  }
  const settledAudits = (path: string) => {
    using sql = new Database(path)
    return sql.query("SELECT id,status,detail_json FROM flows_time_travel_audits WHERE id LIKE 'recover-%' ORDER BY id")
      .all().map(row => ({...row, detail_json: JSON.parse(row.detail_json)}))
  }
  assert.deepEqual(settledAudits(blood), settledAudits(js))
  console.log(`Matched the pinned time-travel schema, 51 snapshot queries, 25 lineage queries, 48 attempt and archive queries, 75 state queries, 8 root fork and 2 carried fork publications, and cross-runtime fork reservations, rewind audits, terminal recovery and two archive generations with seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
