// Run with Bun against Smithers ab9230be5 and Effect 4.1.1. The optional
// Control adapter is never installed. The original tick runs on TestClock
// with the real in-memory TestTriggers store and a local, idempotent runner.
import { mock } from "bun:test"
import { createHash } from "node:crypto"
import { resolve } from "node:path"

if (!process.argv[2]) throw Error("Expected the Smithers repository root")
const base = resolve(process.argv[2], "packages/smithers/agent/triggers/src")
const source = (file: string) => import(resolve(base, file + ".ts"))
const { Effect } = await import(Bun.resolveSync("effect", base))
const { TestClock } = await import(Bun.resolveSync("effect/testing", base))
mock.module("@smthrs/control/Control", () => ({}))
const Cron = await source("Cron")
const Due = await source("internal/DueOccurrences")
const Claims = await source("ClaimDecision")
const Store = await source("TriggerStore")
const Scheduler = await source("Scheduler")
const TestTriggers = await source("test/TestTriggers")

// Share expectations, never a scheduler implementation. Fail on either a
// missing native comparison or a divergence from the pinned reference.
const native = await Bun.file(new URL("../src/reference_tests.blood", import.meta.url)).text()
const expected = new Set([...native.matchAll(/assert fingerprint\(\w+\) == "([a-f0-9]{64})"/g)].map(m => m[1]))
function digest(group: string, lines: string[]) {
  if (process.argv.includes("--rows")) console.log(lines.join("\n"))
  const hash = createHash("sha256").update(lines.join("\n")).digest("hex")
  console.log(group, lines.length, hash)
  if (!expected.delete(hash)) throw Error("No matching native expectation for " + group)
}

const schedules = [
  "* * * * *", "0 */3 * * *", "*/7 5/10 3-9/3 * * mon-fri", "0 0 29 FeB *",
  "30 3 1,15 * sun", "0 0 */2 * 7", "1-9/3 2,33 20-23 * Jun-Dec 2-5",
  "30 0 1-31/3 Jan,may *", "59 59 23 31 12 *", "0 0 12 31 2 fri",
  "13 5 11 */3 */2 */2", "1/8 0 * * 0-7", "0 23 * * SAT", "5 0 5 * * *"
]
const instants = [-2203891200123, -172800001, -1001, -1, 0, 1200, 44123000, 951782400000,
  1709164799999, 1735689600457, 1772341234000, 4107542400000]
const dates: string[] = []
for (const expression of schedules) {
  const parsed = await Effect.runPromise(Cron.parse(expression, "UTC"))
  for (const instant of instants) {
    const from = new Date(instant)
    const next = await Effect.runPromise(Cron.next(parsed, from))
    const prev = await Effect.runPromise(Cron.previousAtOrBefore(parsed, from))
    dates.push([expression, instant, prev.getTime(), next.getTime(), Scheduler.idempotencyKey("sched", next.getTime())].join("|"))
  }
}
digest("calendar", dates)

const errors: string[] = []
for (const raw of ["", "1", "0 0 30 2 *", "0 0 31 4 *", "1-0 0 * * *", "0 0 * 0 *",
  "1e1 0 * * *", "0 */0 * * *", "0 0 * * 8", "*/60 * * * *", "0/ 0 * * *", "0 0 * sept *"]) {
  const failure = await Effect.runPromise(Effect.flip(Cron.parse(raw)))
  errors.push(raw + "|" + failure.code)
}
digest("errors", errors)

const boundaries: string[] = []
const options = [undefined, 0, 60000, 90001, 180000, 600000]
for (const policy of ["none", "one", "all"]) {
  for (const cap of [0, 1, 2, 6]) {
    for (let i = 0; i < 12; i++) {
      const trigger = {
        id: "a", flowId: "f", enabled: true, input: null, revision: 1,
        cron: "* * * * *", catchUp: policy, maxCatchUp: cap, overlap: "skip",
        registeredAt: i === 0 ? undefined : 0,
        lastFiredAt: i % 4 === 2 ? 120000 : undefined,
        resumedAt: i % 3 === 1 ? 179900 : undefined,
      }
      const due = await Effect.runPromise(Due.compute(trigger, 240100, options[i % options.length], i < 6 ? 99 : 100))
      boundaries.push([due.watermark, ...due.occurrences].join("|"))
    }
  }
}
digest("due", boundaries)

const policies = ["skip", "buffer-one", "supersede"]
const decisions: string[] = []
const part = (w: any) => [w._tag, w.occurrence, w.outcome, w.whileOpen, w.runId, w.expected,
  w.activeRunId, w.pending, w.reservationId, w.claimedAt].map(x => x ?? "").join("/")
for (const overlap of policies) {
  for (let mode = 0; mode < 7; mode++) {
    for (const existing of [undefined, null, "buffered", "completed"]) {
      for (const resumeBuffered of [false, true]) {
        const id = "n:a"
        const held = mode === 0 ? undefined : mode === 1 ? "run" : Store.reservationId(id, mode === 4 ? 5 : 3, "old")
        const snapshot = {
          revision: 1, enabled: true, overlap, activeRunId: held, activeClaimedAt: mode === 2 ? 1 : 0,
          pending: mode % 2 === 1 ? 6 : 1,
          existingFire: existing === undefined ? undefined : { outcome: existing, runId: "run" },
          activeFire: mode === 5 ? undefined : { outcome: null, runId: mode === 6 ? "run" : undefined }
        }
        const decision = Claims.decide({
          fire: { triggerId: id, occurrence: 5, expectedRevision: 1, resumeBuffered },
          snapshot, reservationId: Store.reservationId(id, 5, "new"), claimedAt: 300000
        })
        decisions.push([decision.claim.action ?? "duplicate", decision.claim.reservationId ?? "",
          decision.claim.activeRunId ?? "", ...decision.writes.map(part)].join("|"))
      }
    }
  }
}
digest("decisions", decisions)

const ticks: string[] = []
for (const overlap of policies) {
  const active = new Set<string>()
  let starts = 0, cancels = 0
  const runner = Scheduler.makeRunner({
    start: (input: {idempotencyKey:string}) => Effect.sync(() => {
      active.add(input.idempotencyKey)
      starts++
      return input.idempotencyKey
    }),
    inspect: (id: string) => Effect.succeed(active.has(id) ? "active" : "completed"),
    cancel: (id: string) => Effect.sync(() => { active.delete(id); cancels++ })
  })
  await Effect.runPromise(Effect.gen(function*() {
    const store = yield* Store.TriggerStore
    const id = "hourly"
    yield* store.register({ id, flowId: "report", enabled: true, input: null, cron: "* * * * *",
      overlap, catchUp: "none", maxCatchUp: 0 })
    let since
    for (const now of [30000, 61001, 121002, 181003, 182000, 241000, 242000]) {
      if (now === 182000 || now === 242000) active.clear()
      yield* TestClock.setTime(now)
      const result = yield* Scheduler.tick({ since }).pipe(Effect.provideService(Scheduler.Runner, runner))
      since = result.watermark
      const held = yield* store.inspect(id)
      const history = yield* store.history()
      ticks.push([overlap, result.at, since, starts, cancels, held.activeRunId ?? "", held.pendingAt ?? "",
        ...history.items.map((f:any) => [f.occurrence, f.outcome, f.runId ?? ""].join("/"))].join("|"))
    }
  }).pipe(Effect.provide(TestTriggers.layer), Effect.provide(TestClock.layer())))
}
digest("ticks", ticks)
if (expected.size) throw Error("Some native expectations were not checked")
