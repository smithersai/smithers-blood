// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { Database } from "bun:sqlite"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "database/package.json"))
const Effect = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Compose = await import(join(flows, "database/src/Migrations.ts"))
const Engine = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const binary = resolve(process.argv[2])
const directory = mkdtempSync(join(realpathSync(tmpdir()), "blood-migration-upstream-"))
const apply = (filename: string, sets = Engine.sets) =>
  Effect.runPromise(Compose.run(sets).pipe(Effect.provide(BunDatabase.layer({ filename, settings: {} }))))
const cli = (filename: string) => {
  const result = Bun.spawnSync([binary, "database", "migrate", "--state", filename, "--json"])
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.equal(result.stderr.toString(), "")
  return JSON.parse(result.stdout.toString())
}
const priorSets = Engine.sets.map(set => ({
  ...set,
  migrations: Object.fromEntries(Object.entries(set.migrations).filter(([key]) =>
    (set.namespace !== "journal" || Number(key.slice(0, 4)) < 6) &&
    (set.namespace !== "engine-store" || Number(key.slice(0, 4)) < 9)
  )),
}))
const run = "run🚀"
const flow = "Flow/雪"
const seed = (name: string) => {
  using db = new Database(name)
  db.query(`INSERT INTO flows_runs
      (run_id,status,created_at_ms,owner_host_id,owner_pid,owner_nonce,heartbeat_at_ms,state_json)
      VALUES (?, 'running', 0, 'old-host', 20, 'nonce', 12, ?)`).run(run, JSON.stringify({ flowName: flow }))
  db.query(`INSERT INTO flows_clock_deadlines
    (flow_name,execution_id,clock_name,deferred_name,due_at_ms,completed_at_ms) VALUES (?,?,?,?,?,?)`)
    .run(flow, run, "clock-A", "wake", 74, 75)
  db.query(`INSERT INTO flows_clock_deadlines
    (flow_name,execution_id,clock_name,deferred_name,due_at_ms,completed_at_ms) VALUES (?,?,?,?,?,NULL)`)
    .run(flow, run, "clock-B", "later", 150)
  const record = db.query(`INSERT INTO flows_deferred_completions
    (flow_name,execution_id,deferred_name,exit_json,metadata_json,completed_at_ms,consumed_at_ms) VALUES (?,?,?,?,?,?,?)`)
  record.run(flow, run, "wake", '{"_tag":"Success","value":"雪"}', '{"caller":"js"}', 75, 76)
  record.run(flow, run, "other", '{"_tag":"Success","value":null}', null, 100, null)
  const journal = db.query(`INSERT INTO flows_journal_events
    (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json) VALUES (?,?,?,?,?,?,?,?,?)`)
  journal.run(run, 6, "existing", "host", 0, 74, "flows.engine.clock-scheduled",
    JSON.stringify({flowName: flow, executionId: run, clockName: "clock-A", deferredName: "wake", dueAtMs: 74}), "{}")
  // A legacy compacted receipt makes the clock-completed insert a no-op.
  // The next backfill fact still uses the following sequence number.
  const hash = createHash("sha256").update(JSON.stringify(["flows.engine.clock-completed", flow, run, "clock-A"])).digest("hex")
  const source = `flows.engine.backfill:${hash}`
  const event = `flows:event:${run.length}:${run}${source.length}:${source}0`
  db.query("INSERT INTO flows_journal_dedup VALUES (?,?,0,?,5,?)").run(run, source, event, "a".repeat(64))
  db.run("UPDATE flows_migrations SET name='step-cache_sweep_indexes' WHERE migration_id=2002")
}
const inspect = (name: string) => {
  using db = new Database(name)
  const schema = db.query("SELECT name, type, sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY name").all()
    .map(({ name, type, sql }) => ({ name, type, sql: sql.replace(/\s+/g, " ").trim() }))
  const ledger = db.query("SELECT migration_id AS id, name FROM flows_migrations ORDER BY migration_id").all()
  const facts = db.query("SELECT * FROM flows_journal_events ORDER BY run_id, seq").all()
  const leases = db.query("SELECT * FROM flows_consensus_leases ORDER BY run_id").all()
  return {schema, ledger, facts, leases}
}

try {
  const pureJs = join(directory, "fresh-js.sqlite")
  const pureBlood = join(directory, "fresh-blood.sqlite")
  await apply(pureJs)
  assert.equal(cli(pureBlood).length, 28)
  assert.deepEqual(inspect(pureBlood), inspect(pureJs))
  assert.deepEqual(cli(pureJs), [])
  assert.deepEqual(await apply(pureBlood), [])

  const jsUpgrade = join(directory, "upgrade-js.sqlite")
  const bloodUpgrade = join(directory, "upgrade-blood.sqlite")
  await apply(jsUpgrade, priorSets)
  await apply(bloodUpgrade, priorSets)
  seed(jsUpgrade)
  seed(bloodUpgrade)
  const expected = await apply(jsUpgrade)
  assert.deepEqual(cli(bloodUpgrade), expected.map(([id, name]) => ({ id, name })))
  const upgraded = inspect(bloodUpgrade)
  assert.deepEqual(upgraded, inspect(jsUpgrade))
  assert.deepEqual(upgraded.facts.map(fact => fact.seq), [6, 8, 9, 10, 11])
  assert.equal(upgraded.leases[0].granted_at_ms, 12)
  assert.deepEqual(cli(bloodUpgrade), [])
  assert.deepEqual(await apply(bloodUpgrade), [])
  console.log("Matched the pinned Effect migrator's complete SQLite schema, ledger, old aliases, lease transfer and byte-for-byte deferred facts.")
} finally {
  rmSync(directory, { recursive: true })
}
