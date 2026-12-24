// Run from the pinned Smithers checkout after installing its dependencies.
import assert from "node:assert/strict"
import { Database } from "bun:sqlite"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve(process.cwd(), "packages/smithers/flows")
const require = createRequire(join(flows, "engine-store/package.json"))
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Layer: typeof import("effect/Layer") = await import(pathToFileURL(require.resolve("effect/Layer")).href)
const Migrate = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(join(flows, "database/src/DurableWriter.ts"))
const CacheStore = await import(join(flows, "step-cache/src/CacheStore.ts"))
const Compensation = await import(join(flows, "time-travel/src/internal/Compensation.ts"))
const Registry = await import(join(flows, "time-travel/src/internal/EffectHandlerRegistry.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "smithers-effect-assessment-upstream-"))

try {
  const filename = join(scratch, "migrated.sqlite")
  const sqlite = BunDatabase.layer({ filename, settings: {} })
  await Effect.runPromise(Migrate.run.pipe(Effect.provide(sqlite)))
  const cache = CacheStore.layer.pipe(Layer.provide(DurableWriter.layer()), Layer.provide(sqlite))
  const services = Layer.merge(cache, Registry.layerNoop)
  const runId = "upstream-effect-preflight"
  const common = { runId, lineageId: runId, status: "succeeded", durableBoundary: true, providerStream: false }
  const effects = [
    { ...common, id: "has-cache", seq: 0, kind: "read", tier: "sealed", cacheKey: "existing" },
    { ...common, id: "no-cache", seq: 2, kind: "read", tier: "sealed", cacheKey: "absent" },
    { ...common, id: "no-key", seq: 3, kind: "read", tier: "sealed", residue: "Read residue" },
    { ...common, id: "workspace", seq: 5, kind: "edit", tier: "compensable", changeId: "pre-image" },
    { ...common, id: "remote", seq: 7, kind: "publish", tier: "irreversible" },
  ]
  const db = new Database(filename)
  try {
    db.query(`
      INSERT INTO flows_step_cache (key_digest, result_json, meta_json, created_at_ms, recorded_run_id, recorded_event_seq)
      VALUES ('existing', 'null', '{}', 0, 'older-run', 0)
    `).run()
    const insert = db.query(`
      INSERT INTO flows_journal_events
        (run_id, seq, event_id, source_id, source_seq, emitted_at_ms, event_type, payload_json, meta_json)
      VALUES (?, ?, ?, 'assessment-fixture', ?, 0, 'flows.time-travel.effect-boundary', ?, '{}')
    `)
    for (const effect of [...effects].reverse()) {
      insert.run(runId, effect.seq, `effect-assess-${effect.seq}`, effect.seq, JSON.stringify({ version: 1, effect }))
    }
  } finally {
    db.close()
  }

  for (const [change, wholeRepo, operation] of [
    [undefined, false, undefined],
    ["change", false, undefined],
    ["change", true, undefined],
    ["change", true, "operation"],
  ] as const) {
    const args = [binary, "journal", "assess-effects", runId, "--state", filename, "--json"]
    if (change !== undefined) args.push("--target-change", change)
    if (wholeRepo) args.push("--whole-repo")
    if (operation !== undefined) args.push("--target-operation", operation)
    const native = Bun.spawnSync(args)
    assert.equal(native.exitCode, 0, native.stderr.toString())
    const expected = await Effect.runPromise(Compensation.assess([...effects].reverse(), change, {
      wholeRepo, targetOperationId: operation,
    }).pipe(Effect.provide(services)))
    assert.deepEqual(JSON.parse(native.stdout.toString()), JSON.parse(JSON.stringify(expected)))
  }
  console.log("Native preflight matched pinned Compensation.assess across sealed, workspace and irreversible effects.")
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
