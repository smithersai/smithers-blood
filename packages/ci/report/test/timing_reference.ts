// Exercise the original schema, accessor bodies and Timing.ts, with no runner.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { spawnSync } from "node:child_process"
import * as Schema from "effect/Schema"
import { ReplayReport, comparisonOf, observedTimings, differentTargetCounts } from "./contract/ReplayReport.ts"
import { recommendationOf, targetCounts, timingOf } from "./report/Timing.ts"

const read = (file: string) => JSON.parse(readFileSync(file, "utf8"))
const decode = Schema.decodeUnknownSync(ReplayReport)
const reused = read("timing_reuse.json")
const partial = read("timing_partial.json")
const example = read("example.json")
type Input = typeof reused
const cases: Array<{ label: string, raw: string, valid: boolean }> = []
const wire = (label: string, raw: string, valid = true) => cases.push({ label, raw, valid })
const check = (label: string, report: Input, valid = true) => wire(label, JSON.stringify(report), valid)
const alter = (label: string, change: (r: Input, p: Input) => void, valid = true, original = reused) => {
  const r = structuredClone(original)
  change(r, r.commits[0])
  check(label, r, valid)
}

function reference({ label, raw, valid }: typeof cases[number]) {
  let value: ReplayReport
  try {
    value = decode(JSON.parse(raw))
  } catch (error) {
    if (valid) throw new Error(label, { cause: error })
    return null
  }
  assert.ok(valid, `${label} should be rejected by the upstream schema`)
  const timing = timingOf(value)
  assert.deepEqual(timing.sample, comparisonOf(value), label)
  const result = {
    observed: observedTimings(value), timing,
    recommendation: recommendationOf(value), targetCounts: targetCounts(value),
  }
  // Compare the typed projection even for a deliberately stricter host refusal.
  const accepted = value.commits.every(({ baseline, normal }) =>
    [baseline, normal].every(run => Number.isSafeInteger(run.counts.hit + run.counts.ran)))
  return JSON.parse(JSON.stringify({ report: value, result, different: value.commits.map(differentTargetCounts), accepted }))
}

function compare() {
  const categories = new Map<string, number>()
  let transportRefusals = 0
  const add = (tag: string) => categories.set(tag, (categories.get(tag) ?? 0) + 1)
  for (let at = 0; at < cases.length; at += 32) {
    const rows = cases.slice(at, at + 32)
    const input = rows.map(({ raw }) => raw).join("\n") + "\n"
    const native = spawnSync(process.argv[2]!, [], { input, encoding: "utf8", maxBuffer: 8388608, timeout: 15000 })
    assert.equal(native.status, 0, native.stderr || native.error?.message)
    const actual = native.stdout.trimEnd().split("\n")
    assert.equal(actual.length, rows.length)
    for (const [index, row] of rows.entries()) {
      const want = reference(row)
      const got = JSON.parse(actual[index]!)
      assert.deepStrictEqual(got, want, row.label)
      if (want?.accepted === false) transportRefusals++
      add(want?.result.recommendation.decision ?? "invalid")
    }
  }
  console.log(cases.length, "full replay comparisons", Object.fromEntries(categories))
  assert.equal(transportRefusals, 4)
  console.log(transportRefusals, "additional intentional unsafe count-sum refusals at the transport")
}

check("upstream example", example)
check("reuse at threshold", reused)
alter("offsetting per-commit changes cancel in the totals", r => {
  r.commits[0].normal.counts.ran -= 1
  r.commits[1].normal.counts.ran += 1
})
for (const ran of [6, 7, 8]) {
  alter("40 baseline vs 33 hits plus " + ran, (_, p) => {
    p.baseline.counts = { hit: 0, ran: 40, failed: 0, skipped: 0 }
    p.normal.counts = { hit: 33, ran, failed: 0, skipped: 0 }
  })
}
alter("swapped run and hit counts", (_, p) => { p.baseline.counts = { hit: 4, ran: 0, failed: 0, skipped: 0 } })
alter("mismatched counts with missing warmup", (r, p) => { p.normal.counts.hit = 1; r.cold = "no parent" })
alter("mismatched counts and withheld cache", (r, p) => { p.normal.counts.ran = 1; r.withheld = ["unavailable"] })
check("imported partial coverage", partial)
alter("nullable comparison", r => { r.comparison = null })
alter("invalid optional", r => { r.flaky = null }, false)

const jobs = { replayed: 1, total: 1 }
const mismatch = { mode: "normal", label: "unit", baseline: "pass", got: "fail" }
const runner = { job: "build", action: "archive", why: "on the runner" }
const omission = { job: "matrix", reasons: [{ feature: "arch", detail: "" }] }
const missing = { feature: "toolchain", detail: "not available" }
const versions = [{ job: "test", tool: "node", asked: "22", found: "26" }]
const asked = { jobs: ["unit"], needed: [{ job: "setup", for: ["unit"] }], notAsked: 4, variant: { os: "linux" } }
const firstRun = { commit: "before", baselineMs: 11 }
const stale = {
  recommendation: { decision: "trial", reason: "ignore this", next: "ignore", wallSavedMs: 500000, workSavedMs: -4 },
  comparison: comparisonOf(decode(reused)),
  baselineWallMs: 5e5, normalWallMs: 1, speedup: 5e5,
}
const patch = (label: string, value: Input, valid = true) => check(label, { ...reused, ...value }, valid)
const measured = (times: number[][]) => ({
  ...reused, ...stale,
  commits: times.map(([before, after], i) => {
    const pair = structuredClone(reused.commits[0])
    pair.commit = "commit-" + i
    pair.baseline.wallMs = before
    pair.normal.wallMs = after
    return pair
  }),
})
const missingJobs = structuredClone(reused)
delete missingJobs.jobs
for (const c of missingJobs.commits) delete c.jobs
check("legacy jobs absent", missingJobs)
check("legacy jobs last only", { ...missingJobs, jobs })
check("native", { ...missingJobs, targets: ["//:target"] })
check("native, partial", { ...missingJobs, targets: ["//:target"], jobs: { total: 2, replayed: 1 } })
check("empty native targets", { ...missingJobs, targets: [] })

for (const [key, extra] of Object.entries({
  empty: { commits: [] }, native: { targets: ["x"] }, emptyTargets: { targets: [] }, completeWarmup: { firstRun: { ...firstRun, normalMs: 0, fastMs: 2 } },
  missedWarmup: { firstRun }, cold: { cold: "no earlier commit" }, versions: { toolVersions: versions },
  asked: { asked }, toolsAndSteps: { ...stale, runnerSteps: [runner], toolVersions: versions, withheld: ["remote"] },
  omittedCommit: { notReplayedCommits: [{ commit: "a", reason: "" }] }, withheld: { withheld: ["remote"] },
  retry: { reruns: { count: 2, ms: 31 } }, noRetries: { reruns: { count: 0, ms: 0 } },
  allMismatch: { mismatches: 1, stopped: "stopped", flaky: 1 }, disagree: { mismatches: 2 },
  stopped: { stopped: "stopped", flaky: 1 }, flaky: { flaky: 1, withheld: ["cache"] },
  abortedFast: { fastNotMeasured: "stopped" }, savedFastNoPairs: { fastWallMs: 9999 },
  noSpeedup: { speedupCommits: 0 }, staleCount: { speedupCommits: 2 }, correctCount: { speedupCommits: 3 },
  coverage: { jobs: { total: 3, replayed: 2 } }, smaller: { jobs }, allZeroJobs: { jobs: { total: 0, replayed: 0 } },
  emptyOptionals: { notRead: [], runnerSteps: [], notReplayed: [], stepsLeftOut: [], toolVersions: [], withheld: [], notReplayedCommits: [] },
  mixedData: { ...stale, cold: "no parent", asked, withheld: ["cache"], toolVersions: versions, firstRun },
  recorder: { recorder: { name: "strace", why: "available" }, replayElapsedMs: 17, trialMs: 14, appliedMs: 11,
    startCost: { commitMs: 11, startMs: 17 }, diskHeldBytes: 421, model: { ms: 1.5, questions: 5 } },
  none: { recorder: { name: "none" }, selection: { rows: -3, selected: 0, failures: 1, failedChanges: 1, selectionRate: -4 } },
  future: { extra: "ignored at the top level", fixture: 4 },
})) patch(key, extra)

for (const [key, entry] of Object.entries({ notRead: missing, notReplayed: omission, stepsLeftOut: runner, runnerSteps: runner })) {
  patch("omitted " + key, { [key]: [entry] })
  alter("one commit " + key, (_, p) => { p[key] = [entry] })
}
for (const [label, value] of Object.entries({
  normal: mismatch, fast: { ...mismatch, mode: "fast", baseline: "flaky", got: "skipped" },
  applied: { ...mismatch, cause: "generated config" },
})) alter("mismatch " + label, (_, p) => { p.mismatches = [value] })

alter("repeated commit", (r, p) => { p.commit = r.commits[1].commit })
alter("single missing jobs", (_, p) => { delete p.jobs })
alter("commit total exceeds report", (_, p) => { p.jobs = { total: 3, replayed: 3 } })
alter("failed baseline only", (_, p) => { p.baseline.ok = false })
alter("failed normal only", (_, p) => { p.normal.ok = false })
alter("two matching failures", (r, p) => { p.baseline.ok = p.normal.ok = false; r.speedupCommits = 2 })
alter("missing CPU", (_, p) => { delete p.normal.cpuMs })
alter("work regression", (_, p) => { p.normal.workMs = 330000 })
alter("failure detail", (_, p) => {
  p.normal.failures = [{ step: "test", reason: "failed locally", exitCode: -7, command: "", fix: "" }]
})
alter("not reused", (_, p) => {
  p.normal.notReused = [{ step: "lint", reason: "input changed", kept: true, fix: "commit file",
    command: "lint", variantOf: "matrix" }]
})
alter("detailed parts", (_, p) => {
  p.normal.parts = { ms: { "start": 12.75, "a/b": -3, "": 4 }, cpuMs: { total: 6 } }
  p.skipped = [{ label: "lint", skipReason: "predicted-safe", reason: "" }]
})
for (const side of ["baseline", "normal"]) {
  alter(side + " zero time", (_, p) => { p[side].wallMs = 0 })
  for (const counts of [{ cancelled: 1 }, { failed: 1 }, { skipped: 1 }, { ran: 0, hit: 0 }, { cancelled: 0 }]) {
    alter(side + " " + JSON.stringify(counts), (_, p) => { Object.assign(p[side].counts, counts) })
  }
}

for (const [index, times] of [
  [[5000, 5000], [10000, 5001]], [[0, 1]], [[1, 0]], [[0, 0]], [[100, 200]], [[200, 100]],
  [[32000, 33000], [24000, 4000], [24000, 3000]],
  [[6000, 1001], [6000, 1001], [6000, 1001]],
  [[60000, 55000], [60000, 55000], [60000, 55000]],
  [[60000, 1000], [60000, 1000], [60000, 59999], [60000, 59999]],
  [[60000, 1000], [60000, 1000], [60000, 300000]],
  [[60000, 1000], [60000, 1000], [60000, 61000]],
  [[1e300, 3e299], [4e299, 2e299], [2e299, 1e299]],
  [[1.125, 0.1235], [0.125, 9.5], [51.625, 2.9875]],
].entries()) check("paired samples " + index, measured(times))

for (const value of [0.5, 949.5, 950, 1049.99, 1050, 59949, 59950, 60000.3, 3599499, 3599500, 3600000, 3899500, 3660000, 1e24, 2.45e95]) {
  const flat = measured([[4000, 3999], [4000, 4000], [4000, 4000]])
  for (const pair of flat.commits) {
    pair.baseline.workMs = 3900
    pair.normal.workMs = 100
    pair.normal.parts = { ms: { start: value } }
  }
  check("startup " + value, flat)
  if (value === 950) {
    alter("missing start", (_, p) => { p.normal.parts.ms = {} }, true, flat)
    alter("negative start", (_, p) => { p.normal.parts.ms = { start: -1 } }, true, flat)
  }
}
for (const ratio of [0.0003, 0.001, 0.9523809523809523, 0.953, 0.99999, 1, 1.0499999999999998, 1.05, 8, 1000.01]) {
  check("headline " + ratio, measured([[ratio, 1]]))
}
for (const hits of [[0, 2, 0, 1, 0], [0, 0, 1], [0, 0, 0], [1, 1, 1]]) {
  const mixed = measured(hits.map(hit => [50000, hit ? 49000 : 53000]))
  mixed.commits.forEach((pair, i) => {
    pair.normal.counts.hit = hits[i]
    pair.normal.counts.ran = 4 - hits[i]!
    pair.normal.workMs = 125000
  })
  check("reuse " + hits, mixed)
  for (const pair of mixed.commits) pair.normal.wallMs = 50000
  check("tied " + hits, mixed)
  for (const pair of mixed.commits) pair.normal.wallMs = 40000
  check("trial " + hits, mixed)
}
for (const condition of ["full", "partial", "missing", "interrupted", "failure", "no total"]) {
  const fast = structuredClone(reused)
  if (condition !== "no total") fast.fastWallMs = 500
  for (const pair of fast.commits) pair.fast = { ...pair.normal, wallMs: 2 }
  if (["partial", "failure", "missing"].includes(condition)) delete fast.commits[1].fast
  if (condition === "failure") fast.commits[1].baseline.ok = fast.commits[1].normal.ok = false
  if (condition === "interrupted" || condition === "missing") fast.stopped = "interruption"
  check("fast " + condition, fast)
}
wire("version decimal", JSON.stringify(reused).replace('"version":1', '"version":1.0'))
wire("exponent integer", JSON.stringify(reused).replace('"mismatches":0', '"mismatches":0e2'))

for (const field of ["repository", "version", "commits", "mismatches", "baselineWallMs", "normalWallMs", "speedup"]) {
  alter("missing " + field, r => { delete r[field] }, false)
}
for (const field of ["baseline", "normal", "changedFiles", "commit", "mismatches"]) {
  alter("missing pair " + field, (_, p) => { delete p[field] }, false)
}
for (const field of ["hit", "ran", "failed", "skipped"]) {
  alter("missing count " + field, (_, p) => { delete p.normal.counts[field] }, false)
}
for (const field of ["ok", "wallMs", "workMs", "counts"]) {
  alter("missing run " + field, (_, p) => { delete p.normal[field] }, false)
}
for (const [key, value] of Object.entries({
  version: 2, repository: "", commits: false, baselineWallMs: -0.001, normalWallMs: "0", speedup: "22",
  jobs: { total: 2, replayed: 0.5 }, notRead: [{ detail: "" }], runnerSteps: [{ ...runner, why: "" }],
  stepsLeftOut: [{ ...runner, action: "" }], notReplayed: [{ ...omission, job: "" }], flaky: -1,
  mismatches: 2 ** 53, speedupCommits: 0.1, diskHeldBytes: -1, trialMs: -0.05, replayElapsedMs: -2, appliedMs: -5,
  startCost: { commitMs: 1, startMs: -1 }, cold: "", stopped: "", firstRun: { ...firstRun, normalMs: null },
  reruns: { count: 1, ms: -1 }, normalCpuMs: -1, baselineCpuMs: false, fastCpuMs: -1, fastWallMs: -1,
  fastNotMeasured: "", selection: { rows: 1.5, selected: 0, failures: 0, failedChanges: 0, selectionRate: 0 },
  recorder: { name: "other" }, model: { ms: 1, questions: 1.5 }, withheld: [""], targets: [""],
  notReplayedCommits: [{ commit: "", reason: "" }], toolVersions: [{ ...versions[0], asked: "" }],
  asked: { ...asked, needed: [{ job: "setup", for: [""] }] },
  comparison: { ...stale.comparison, normalMedianMs: -1 }, recommendation: { ...stale.recommendation, next: "" },
})) patch("invalid " + key, { [key]: value }, false)

for (const [key, bad] of Object.entries({
  wallMs: -1, workMs: -0.5, cpuMs: "short", ok: "true", counts: { ...reused.commits[0].normal.counts, hit: 0.1 },
  parts: { ms: { start: "5" } }, failures: [{ step: "", reason: "abc" }], notReused: [{ step: "lint", reason: "cache", kept: true, command: "" }],
})) alter("invalid run " + key, (_, p) => { p.normal[key] = bad }, false)
for (const [key, bad] of Object.entries({
  changedFiles: -1, commit: "", jobs: { replayed: -1, total: 1 }, skipped: [{ label: "test", skipReason: "predicted-safe", score: 1.1 }],
  mismatches: [{ ...mismatch, mode: "baseline" }], model: { ms: -1 }, fast: { ...reused.commits[0].normal, wallMs: -0.5 },
})) alter("invalid commit " + key, (_, p) => { p[key] = bad }, false)
for (const bad of [-1, "0", null, [], false, 0.1, 2 ** 53]) {
  alter("invalid cancellation " + bad, (_, p) => { p.baseline.counts.cancelled = bad }, false)
}
alter("empty reason and fix", (_, p) => { p.normal.failures = [{ step: "unit", reason: "" }] }, false)
alter("bad recorded cause", (_, p) => { p.mismatches = [{ ...mismatch, cause: "" }] }, false)
alter("unknown verdict", (_, p) => { p.mismatches = [{ ...mismatch, got: "cancelled" }] }, false)
alter("bad skip reason", (_, p) => { p.skipped = [{ label: "unit", skipReason: "failed" }] }, false)
alter("null optional CPU", (_, p) => { p.normal.cpuMs = null }, false)
alter("empty tool reason", r => { r.recorder = { name: "none", why: "" } }, false)
alter("invalid advice", r => { r.recommendation = { ...stale.recommendation, decision: "adopt" } }, false)
alter("nullable parts", (_, p) => { p.normal.parts = { ms: {}, cpuMs: null } }, false)
alter("unsafe signed integer", (_, p) => { p.normal.failures = [{ step: "unit", reason: "failed", exitCode: -(2 ** 53) }] }, false)
alter("record values must be strings", r => { r.asked = { ...asked, variant: { os: false } } }, false)
alter("over safe integer in sum", r => {
  for (const p of r.commits) {
    p.normal.counts.hit = Number.MAX_SAFE_INTEGER
    p.normal.counts.ran = 0
  }
})
for (const [before, after] of [[0, 0], [1, 2], [1, 1], [0, 1], [1, 0]]) {
  alter("integer precision " + before + "/" + after, (_, p) => {
    p.baseline.counts = { hit: Number.MAX_SAFE_INTEGER, ran: before, failed: 0, skipped: 0 }
    p.normal.counts = { hit: Number.MAX_SAFE_INTEGER, ran: after, failed: 0, skipped: 0 }
  })
}
alter("unicode identities are exact strings", r => { r.commits[0].commit = "Σ"; r.commits[1].commit = "σ" })
wire("negative zero", JSON.stringify(reused).replace('"mismatches":0', '"mismatches":-0'))
wire("quoted tokens", JSON.stringify({ ...reused, repository: '𝒳" / version:1.0 \\ 0e1' }).replace('"version":1', '"version":1e0'))
wire("non-finite", JSON.stringify(reused).replace('"normalWallMs":135000', '"normalWallMs":1e500'), false)
wire("not a JSON object", "[]", false)
wire("truncated", '{"version":1', false)

// Stable cross-platform generated traces. Include ties, tiny binary
// fractions, fat-tailed slow runs, missing CPU readings and partial fast runs.
let seed = 0x9d340562
const rnd = (limit: number) => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return Math.floor(seed / 0x100000000 * limit)
}
for (let i = 0; i < 512; i++) {
  const n = 1 + rnd(9)
  const values = Array.from({ length: n }, () => {
    const baseline = (rnd(1000000) + 1) / 11
    const normal = [baseline, baseline * .89, baseline - 5000, baseline / 100, (rnd(1000000) + 1) / 17][rnd(5)]!
    return [baseline, Math.max(1, normal)]
  })
  const r = measured(values)
  if (rnd(3) === 0) r.targets = ["//:unit"]
  if (rnd(2) === 0) r.fastWallMs = 7
  for (const pair of r.commits) {
    const base = pair.baseline, normal = pair.normal
    base.workMs = (rnd(300000) + 1) / 7
    normal.workMs = (rnd(300000) + 1) / 5
    base.cpuMs = rnd(100000) / 3
    if (rnd(11) === 0) delete normal.cpuMs
    else normal.cpuMs = rnd(100000) / 8
    if (rnd(2)) normal.parts = { ms: { start: rnd(5000) / 9 } }
    normal.counts.hit = rnd(5)
    normal.counts.ran = 4 - normal.counts.hit
    if (rnd(10)) pair.fast = { ...normal, wallMs: rnd(15000) / 2 }
  }
  const first = r.commits[0]
  switch (rnd(20)) {
    case 0: first.baseline.ok = first.normal.ok = false; break
    case 1: first.normal.counts.skipped = 1; break
    case 2: r.toolVersions = versions; break
    case 3: first.fast = undefined; r.fastNotMeasured = "interrupted"; break
    case 4: first.mismatches = [mismatch]; break
    case 5: r.reruns = { count: 1, ms: 37 }; break
    case 6: r.firstRun = firstRun; break
    case 7: first.notRead = [missing]; break
    case 8: r.stopped = "space"; break
  }
  check(`generated ${i}`, r)
}

patch("nullable future field", { extra: null })
alter("extension with known subkeys", (_, p) => {
  p.future = { wallMs: null, cpuMs: null }
  p.normal.parts = { ms: {}, future: null }
})
alter("unknown nested field", (_, p) => { p.normal.counts.future = null })
patch("future nullable metadata", { metadata: { fastNotMeasured: null, modes: [null, 1] } })

// Every optional key other than a report comparison permits omission, not
// an explicit null. Exercise each level of the transport, including arrays.
for (const key of [
  "jobs", "notReplayed", "notRead", "runnerSteps", "stepsLeftOut", "replayElapsedMs", "recommendation", "speedupCommits",
  "trialMs", "appliedMs", "reruns", "firstRun", "startCost", "cold", "fastWallMs", "baselineCpuMs", "normalCpuMs",
  "fastCpuMs", "selection", "model", "fastNotMeasured", "flaky", "notReplayedCommits", "toolVersions", "withheld",
  "targets", "diskHeldBytes", "stopped", "recorder", "asked",
]) patch("null report." + key, { [key]: null }, false)
for (const key of ["jobs", "notReplayed", "notRead", "runnerSteps", "stepsLeftOut", "fast", "skipped", "model"]) {
  alter("null commit." + key, (_, p) => { p[key] = null }, false)
}
for (const key of ["failures", "cpuMs", "parts", "notReused"]) {
  alter("null run." + key, (_, p) => { p.baseline[key] = null }, false)
}
for (const [name, item, keys] of [
  ["recommendation", stale.recommendation, ["wallSavedMs", "workSavedMs", "cpuSavedMs"]],
  ["selection", example.selection, ["testRecall", "changeRecall"]],
  ["firstRun", firstRun, ["normalMs", "fastMs"]],
  ["model", { ms: 1 }, ["questions"]],
  ["recorder", { name: "none" }, ["why"]],
  ["asked", asked, ["variant"]],
] as const) {
  for (const key of keys) patch("null " + name + "." + key, { [name]: { ...item, [key]: null } }, false)
}
for (const key of ["exitCode", "command", "fix"]) {
  alter("null failures." + key, (_, p) => { p.normal.failures = [{ step: "unit", reason: "failed", [key]: null }] }, false)
}
for (const key of ["fix", "command", "variantOf"]) {
  alter("null notReused." + key, (_, p) => {
    p.normal.notReused = [{ step: "unit", reason: "changed", kept: true, [key]: null }]
  }, false)
}
for (const key of ["score", "reason"]) {
  alter("null predicted." + key, (_, p) => { p.skipped = [{ label: "unit", skipReason: "predicted-safe", [key]: null }] }, false)
}
alter("null mismatch.cause", (_, p) => { p.mismatches = [{ ...mismatch, cause: null }] }, false)
alter("null commit model.questions", (_, p) => { p.model = { ms: 1, questions: null } }, false)
alter("null timing map entry", (_, p) => { p.normal.parts = { ms: { start: null } } }, false)
alter("null variant entry", r => { r.asked = { ...asked, variant: { arch: null } } }, false)
compare()
