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
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const source = resolve(process.argv[3] ?? "packages/smithers/control/src/Cancellation.ts")
const { attribute } = await import(pathToFileURL(source).href)
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "smithers-cancel-upstream-"))

interface Request {
  requestedAt: number
  reason?: string
  principal?: { id: string; kind: string; stampedAt: number }
}
interface Evidence {
  runId: string
  parentRunId?: string
  cancelRequestedAt?: number
  cancelledAt?: number
}

let generated = 76631
const choice = (n: number) => {
  generated = (Math.imul(generated, 1664525) + 1013904223) >>> 0
  return (generated >>> 8) % n
}

try {
  const filename = join(scratch, "migrated.sqlite")
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(BunDatabase.layer({ filename, settings: {} }))))
  const db = new Database(filename)
  const expected = new Map<string, unknown>()
  try {
    for (let batch = 0; batch < 84; batch++) {
      const chain: Evidence[] = []
      const requests = new Map<string, Request>()
      for (let level = 0; level < 5; level++) {
        const runId = `round-${batch}-${level}`
        const parentRunId = level === 0 ? undefined : chain[level - 1]!.runId
        const requested = choice(3) === 0 ? undefined : choice(25)
        const cancelledAt = choice(3) === 0 ? undefined : choice(50) / 2
        const state: Evidence = {
          runId, ...(parentRunId === undefined ? {} : { parentRunId }),
          ...(requested === undefined ? {} : { cancelRequestedAt: requested }),
          ...(cancelledAt === undefined ? {} : { cancelledAt }),
        }
        chain.push(state)
        const spawn = parentRunId !== undefined && choice(2) === 0
        db.query(`INSERT INTO flows_runs (run_id,status,created_at_ms,parent_run_id,cancel_requested_at_ms,state_json)
          VALUES (?,'cancelled',1,?,?, '{"flowName":"Differential"}')`)
          .run(runId, spawn ? null : parentRunId ?? null, requested ?? null)
        if (spawn) db.query(`INSERT INTO flows_run_parents (child_id,parent_id,seq) VALUES (?,?,?)`)
          .run(runId, parentRunId!, batch * 5 + level + 1)
        const write = (sequence: number, kind: string, at: number, payload: object) =>
          db.query(`INSERT INTO flows_journal_events
            (run_id,seq,event_id,source_id,source_seq,emitted_at_ms,event_type,payload_json,meta_json)
            VALUES (?,?,?,?,?,?,?,?,'{}')`).run(runId, sequence, `${runId}:${sequence}`, "differential", sequence,
              at, kind, JSON.stringify(payload))
        if (cancelledAt !== undefined) {
          write(0, "flows.engine.interrupted", 60, { outcome: "cancelled", interruptedAtMs: cancelledAt })
        }
        if (choice(4) === 0) {
          const requestedAt = choice(25)
          const reason = choice(2) ? `review-${batch}` : undefined
          const principal = choice(2) ? { id: `actor-${level}`, kind: "user", stampedAt: choice(17) / 2 } : undefined
          requests.set(runId, { requestedAt, ...(reason === undefined ? {} : { reason }),
            ...(principal === undefined ? {} : { principal }) })
          write(1, "control.run.cancel-requested", requestedAt, { reason, principal })
          write(2, "control.run.cancel-requested", requestedAt + 9, { reason: "later request" })
        }
      }
      const projected = attribute({ runs: chain, requests })
      for (const run of chain) expected.set(run.runId, projected.get(run.runId))
    }
    for (const [runId, cancellation] of expected) {
      const result = Bun.spawnSync([binary, "control", "summary", runId, "--state", filename, "--json"])
      assert.equal(result.exitCode, 0, result.stderr.toString())
      assert.deepEqual(JSON.parse(result.stdout.toString()).cancellation, cancellation, runId)
    }
  } finally {
    db.close()
  }
  console.log(`Pinned Control cancellation attribution matched ${expected.size} native run summaries.`)
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
