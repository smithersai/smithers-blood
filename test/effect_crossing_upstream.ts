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
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Migrate = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const EffectRecords = await import(join(flows, "engine-store/src/internal/EffectRecords.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "smithers-effect-crossing-upstream-"))

try {
  const filename = join(scratch, "migrated.sqlite")
  const observations = join(scratch, "observations")
  mkdirSync(observations)
  await Effect.runPromise(Migrate.run.pipe(Effect.provide(BunDatabase.layer({ filename, settings: {} }))))
  const db = new Database(filename, { readonly: true })
  let compared = 0
  try {
    for (const [runId, action, terminal] of [
      ["differential-雪🚀", "publish-external", "succeeded"],
      ["differential-failure", "publish-failing", "unknown"],
    ] as const) {
      const request = {
        runId, hostId: "differential",
        definition: {
          name: "PinnedEffectWire",
          steps: [{ node: { id: "send", kind: "step", priority: 0, dependsOn: [] }, action }],
        },
      }
      const response = Bun.spawnSync([binary, "workflow-example", filename, observations], {
        stdin: Buffer.from(JSON.stringify(request)),
      })
      assert.equal(response.exitCode, 0, response.stderr.toString())
      const attempt = db.query("SELECT step_key_digest FROM flows_attempts WHERE run_id = ?").get(runId) as {
        step_key_digest: string
      }
      const rows = db.query(`
        SELECT source_id, source_seq, event_type, payload_json, meta_json
        FROM flows_journal_events WHERE run_id = ? AND event_type = ? ORDER BY seq
      `).all(runId, EffectRecords.eventType) as Array<{
        source_id: string, source_seq: number, event_type: string, payload_json: string, meta_json: string
      }>
      assert.equal(rows.length, 2)
      const result = JSON.parse(response.stdout.toString())
      for (const [index, status] of (["intended", terminal] as const).entries()) {
        const expected = EffectRecords.boundary({
          id: `${runId}:${attempt.step_key_digest}:1`, kind: "publish-summary", tier: "irreversible",
          runId, lineageId: runId, sourceId: "blood-workflow", attempt: 1,
        }, status, status === "succeeded" ? result.outputs[0].value : undefined)
        const row = rows[index]
        assert.deepEqual([row.source_id, row.source_seq, row.event_type],
          [expected.sourceId, expected.sourceSeq, expected.eventType])
        assert.deepEqual(JSON.parse(row.payload_json), expected.payload)
        assert.deepEqual(JSON.parse(row.meta_json), expected.meta)
        compared += 1
      }
    }
  } finally {
    db.close()
  }
  console.log(`Pinned EffectRecords.boundary matched ${compared} native records after the full engine migrations.`)
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
