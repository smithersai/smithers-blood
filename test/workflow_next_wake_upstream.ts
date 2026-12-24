// Run from the pinned Smithers source workspace with Effect 4.1.1 installed.
import assert from "node:assert/strict"
import { Database } from "bun:sqlite"
import { mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve(process.cwd(), "packages/smithers/flows")
const requirePinned = createRequire(join(flows, "engine-store/package.json"))
const url = (name: string) => pathToFileURL(requirePinned.resolve(name)).href
const local = (name: string) => pathToFileURL(join(flows, name)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Option: typeof import("effect/Option") = await import(url("effect/Option"))
const { RunStore } = await import(url("@smthrs/run-store"))
const EngineState = await import(local("engine-store/src/DurableEngineState.ts"))
const Migrations = await import(local("engine-store/src/Migrations.ts"))
const BunDatabase = await import(local("database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(local("database/src/DurableWriter.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "smithers-hosted-wake-oracle-"))
const seed = 77633
let random = seed
const pick = (bound: number) => {
  random = (Math.imul(random, 1664525) + 1013904223) >>> 0
  return (random >>> 8) % bound
}

try {
  const filename = join(scratch, "engine.sqlite")
  const database = BunDatabase.layer({ filename, settings: {} })
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(database)))

  // Load the pinned function verbatim using its imports. The full EngineStore
  // module also requires the Vibelang interpreter and privileged host wiring.
  const source = readFileSync(join(flows, "engine-store/src/EngineStore.ts"), "utf8")
  const start = source.indexOf("export const nextWake = Effect.fn(")
  assert.ok(start >= 0)
  const origin = join(scratch, "PinnedNextWake.ts")
  writeFileSync(origin, [
    'import { Ownership, RunStore } from ' + JSON.stringify(url("@smthrs/run-store")),
    'import * as DurableEngineState from ' + JSON.stringify(local("engine-store/src/DurableEngineState.ts")),
    ...["Effect", "Option", "Clock", "Duration"].map(module => "import * as " + module + " from " + JSON.stringify(url("effect/" + module))),
    source.slice(start),
  ].join("\n"))
  const { nextWake } = await import(pathToFileURL(origin).href)
  const db = new Database(filename)
  try {
    const ids: Array<string> = ["absent"]
    const epoch = Date.now()
    for (let trial = 0; trial < 144; trial++) {
      const id = "wake-" + trial
      ids.push(id)
      const status = ["pending", "running", "suspended", "completed", "failed", "cancelled"][pick(6)]
      const closed = ["completed", "failed", "cancelled"].includes(status)
      const owner = status === "running"
      const claim = !owner && !closed && pick(3) === 0
      const waiting = status === "suspended" ? ["approval", "event", "timer", "quarantine", "released"][pick(5)] : null
      db.query(`INSERT INTO flows_runs (run_id,status,created_at_ms,started_at_ms,finished_at_ms,state_json,
          owner_host_id,owner_pid,owner_nonce,heartbeat_at_ms,claim_host_id,claim_pid,claim_nonce,claimed_at_ms,
          cancel_requested_at_ms,waiting_reason) VALUES (?,?,?,?,?,'{"flowName":"WakeOracle"}',?,?,?,?,?,?,?,?,?,?)`).run(
        id, status, 1, owner || closed ? 1 : null, closed ? epoch : null,
        owner ? "owner" : null, owner ? 9 : null, owner ? "nonce" : null, owner ? epoch - pick(60000) : null,
        claim ? "claimer" : null, claim ? 2 : null, claim ? "claim" : null, claim ? epoch - pick(60000) : null,
        pick(3) ? null : 0, waiting,
      )
      for (let clock = 0, count = pick(3); clock < count; clock++) {
        db.query(`INSERT INTO flows_clock_deadlines (flow_name,execution_id,clock_name,deferred_name,due_at_ms,completed_at_ms)
          VALUES ('WakeOracle',?,?,?,?,?)`).run(id, "clock" + clock, "DurableClock/clock" + clock,
          epoch + (pick(2) ? 90000 : -100) + pick(20), pick(3) ? null : epoch)
      }
      if (pick(4) === 0) {
        db.query(`INSERT INTO flows_deferred_completions
          (flow_name,execution_id,deferred_name,exit_json,completed_at_ms,consumed_at_ms)
          VALUES ('WakeOracle',?,'WaitFor/gate','{"_id":"Exit","_tag":"Success","value":null}',?,?)`)
          .run(id, epoch, pick(2) ? epoch : null)
      }
    }

    const readUpstream = (id: string) => Effect.runPromise(nextWake(id).pipe(
      Effect.provide(RunStore.layer),
      Effect.provide(EngineState.layer),
      Effect.provide(DurableWriter.layer()),
      Effect.provide(database),
    ))

    for (const id of ids) {
      const before = Date.now()
      const expected = Option.getOrNull(await readUpstream(id) as Option.Option<number>)
      const reply = Bun.spawnSync([binary, "workflow-next-wake", id, "--state", filename, "--json"])
      assert.equal(reply.exitCode, 0, reply.stderr.toString())
      const actual = JSON.parse(reply.stdout.toString())
      const after = Date.now()
      if (typeof expected === "number" && expected >= before && expected <= after) {
        assert.ok(typeof actual === "number" && actual >= before && actual <= after, JSON.stringify({ id, actual, expected }))
      } else assert.equal(actual, expected, id)
    }
    console.log("Matched " + ids.length + " schedules from the pinned EngineStore.nextWake with seed " + seed + ".")
  } finally {
    db.close()
  }
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
