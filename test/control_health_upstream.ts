// Run from the pinned Smithers checkout after installing its dependencies.
import assert from "node:assert/strict"
import { resolve } from "node:path"

const Health = await import(resolve("packages/smithers/control/src/Health.ts"))
const binary = resolve(process.argv[2])
const states = ["accepted", "running", "parked", "waiting-approval", "completed", "failed", "cancelled", "spawning", "exited"]
const activities = ["idle", "needs-input", "working", "unknown"]
const reasons = ["no-progress", "unreachable", "prompt-detected", "ok"]
const baseHealth = ["healthy", "failing", "unknown", "awaiting-human", "runaway-loop", undefined]
const waiting = ["timer", "quota", "approval", "event", "released", undefined]
const outcomes = ["ok", "ok", "timeout", "error", "discarded", "interrupted"]

let seed = 74611
const next = (upper: number): number => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return Math.floor(seed * upper / 2 ** 32)
}

for (let index = 0; index < 144; index += 1) {
  const subjectId = "session:雪"
  const incarnation = "owner"
  const state = states[index % states.length]
  const observations = Array.from({ length: next(13) }, (_, sequence) => ({
    sequence,
    observation: {
      subjectId: next(7) === 0 ? "other-session" : subjectId,
      state: next(4) === 0 ? "running" : state,
      checkerId: "fixture",
      monitorId: `host-${next(4)}`,
      incarnation: next(7) === 0 ? "older-owner" : incarnation,
      evidenceSeq: next(15),
      observedAt: next(6) + 3,
      expiresAt: 11 + next(10),
      durationMs: next(4),
      outcome: outcomes[next(outcomes.length)],
      reason: next(2) === 0 ? "probe-error" : undefined,
      report: next(6) === 0 ? undefined : { activity: activities[next(4)], reason: reasons[next(4)] },
    },
  }))
  const input = {
    subjectId, state, incarnation, observations,
    waitingReason: waiting[next(waiting.length)], baseHealth: baseHealth[next(baseHealth.length)],
    now: next(22), updatedAt: next(22),
    evidenceSeq: next(3) === 0 ? undefined : next(14),
    exitCode: next(3) === 0 ? null : next(4),
  }
  const expected = Health.rollup({ ...input, latest: Health.latestObservation(observations, subjectId, incarnation) })
  const result = Bun.spawnSync([binary, "control", "health", "--json"], {
    stdin: Buffer.from(JSON.stringify(input)),
  })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.deepEqual(JSON.parse(result.stdout.toString()), JSON.parse(JSON.stringify(expected)), JSON.stringify(input))
}
for (const [index, status] of states.filter((state) => state !== "spawning" && state !== "exited").entries()) {
  const run = {runId: "run-雪🚀", flowId: "fixture", createdAt: index, updatedAt: index ** 2, status,
    ownerId: index < 4 ? "incumbent" : undefined, parkedBy: index === 2 ? "parked-owner" : undefined,
    waitingReason: index === 2 ? "approval" : undefined}
  const native = Bun.spawnSync([binary, "control", "incarnation", "--json"], {
    stdin: Buffer.from(JSON.stringify(run)),
  })
  assert.equal(native.exitCode, 0, native.stderr.toString())
  assert.deepEqual(JSON.parse(native.stdout.toString()), { incarnation: Health.runIncarnation(run) })
}
console.log("Native Control health matched the pinned rollup and observation selection on 144 cases, plus seven incarnation digests.")
