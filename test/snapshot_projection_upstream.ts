// Run inside the pinned Smithers source with its Bun VibeLang loader.
import assert from "node:assert/strict"
import { Database } from "bun:sqlite"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"

const { Effect } = await import(createRequire(resolve("package.json")).resolve("effect"))
const { initial, step } = await import(resolve("packages/smithers/flows/time-travel/src/internal/SnapshotProjector.ts"))
const binary = resolve(process.argv[2])
const root = realpathSync(mkdtempSync(join(tmpdir(), "blood-project-oracle-")))
const path = join(root, "state.sqlite")
const plan = "flows.engine.plan-recorded"
const subgraph = "flows.engine.subgraph-appended"
const snapshot = "flows.engine.snapshot-identified"

function run(args: string[], input?: unknown) {
  const result = Bun.spawnSync([binary, ...args], { stdin: input === undefined ? undefined : Buffer.from(JSON.stringify(input)) })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.equal(result.stderr.toString(), "")
  return JSON.parse(result.stdout.toString())
}

let seed = 81689
const pick = (limit: number) => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return Math.floor(seed * limit / 2 ** 32)
}

try {
  run(["database", "migrate", "--state", path, "--json"])
  run(["database", "migrate", "--state", path, "--json", "--time-travel"])
  const db = new Database(path)
  try {
    let compared = 0
    for (let example = 0; example < 12; example++) {
      const runId = `projection-${example}`
      const expected = []
      let state = initial
      for (let seq = 0; seq < 36; seq++) {
        const sourceId = "fixture"
        const eventType = [plan, subgraph, snapshot, snapshot, "unrelated"][pick(5)]!
        const lineageId = ["alpha", "beta", "雪"][pick(3)]!
        const pointer = seq % 4 !== 0 ? { snapshotId: `revision-${seq}` } : { carried: true }
        const payload = eventType === snapshot ? { version: 1, ...pointer, ...(pick(3) ? { operationId: `op-${seq}` } : {}) }
          : pick(3) ? { digest: `digest-${seq}` } : {}
        const event = { runId, seq, eventId: `${runId}:${seq}`, sourceId, sourceSeq: seq, emittedAtMs: seq,
          eventType, payload, meta: { lineageId } }
        db.run("INSERT INTO flows_journal_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
          runId, seq, event.eventId, sourceId, seq, seq, eventType, JSON.stringify(payload), JSON.stringify(event.meta),
        ])
        const next = await Effect.runPromise(step(state, event))
        state = next.state
        if (next.anchor !== undefined) expected.push(next.anchor)
        compared++
      }
      const args = ["time-travel", "project-snapshots", "--state", path, "--json"]
      const cutoff = 4 + pick(25)
      const first = run(args, { runId, pageSize: 1 + pick(10), upTo: cutoff })
      assert.equal(first.anchors, expected.filter(anchor => anchor.frame.seq <= cutoff).length)
      const final = run(args, { runId, pageSize: 1 + pick(10) })
      assert.equal(final.anchors, expected.length - first.anchors)
      assert.equal(run(args, { runId }).anchors, 0)
      const saved = db.query(`SELECT run_id AS runId,lineage_id AS lineageId,seq,change_id AS changeId,
                              operation_id AS operationId,plan_digest AS planDigest
                               FROM flows_time_travel_snapshots WHERE run_id=? ORDER BY seq`).all(runId)
      const anchors = saved.map(({ runId, lineageId, seq, changeId, operationId, planDigest }: any) => ({
        runId, frame: { lineageId, seq }, changeId, ...(operationId === null ? {} : { operationId }),
        ...(planDigest === null ? {} : { planDigest }),
      }))
      assert.deepEqual(anchors, expected)
    }
    console.log(`Compared ${compared} journal rows through native refresh and the pinned Smithers snapshot fold.`)
  } finally {
    db.close()
  }
} finally {
  rmSync(root, { recursive: true, force: true })
}
