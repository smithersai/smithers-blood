// This harness imports a specified Smithers source tree. The policy and CLI
// themselves compile from Blood and have no TypeScript runtime dependency.
import assert from "node:assert/strict"
import { join, resolve } from "node:path"

const [bin, reference] = process.argv.slice(2)
if (!bin || !reference) throw Error("Expected <smithers-ci> <smithers packages/ci/src directory>")
const cli = resolve(bin)
const root = resolve(reference)
const { eligibility, brierSkill } = await import(join(root, "factory/Eligibility.ts"))
const { selectedUnits, supportRequired } = await import(join(root, "factory/Training.ts"))
const { DEFAULTS } = await import(join(root, "factory/Preferences.ts"))
const scores = Array.from({ length: 35 }, (_, i) => ({
  unit: `module-雪-🩸-${i}`, rank: (i * 29) % 11, upperRiskPpm: (i * 37_013) % 1_000_000,
}))
const skilled = [{ riskPpm: 700000, failed: true }, { riskPpm: 20000, failed: false }]
let count = 0
let active = 0
function compare(confidenceBps: number, risks: number[][], options: Record<string, unknown> = {}) {
  const input = {
    preferences: { ...DEFAULTS, confidenceBps }, stage: "unsafe", psi: 0.25,
    modelValid: true, modelStale: false, activeIncident: false, killSwitch: false, stratumCertified: true,
    calibration: skilled,
    frontier: risks.map((failedUnitRiskPpm, i) => ({ change: `item-${i}`, failedUnitRiskPpm })), ...options,
  }
  const verdict = eligibility(input)
  const selected = selectedUnits(scores, { full: !verdict.omit, thresholdPpm: verdict.thresholdPpm })
  const run = Bun.spawnSync([cli, "factory", "calibrate"], {
    stdin: Buffer.from(JSON.stringify({ input, scores })), stdout: "pipe", stderr: "pipe",
  })
  assert.equal(run.exitCode, 0, run.stderr.toString())
  assert.deepStrictEqual(JSON.parse(run.stdout.toString()), { verdict, selected }, `case ${count} at ${confidenceBps}`)
  count++
  if (verdict.omit) active++
}

const caught = (n: number) => Array.from({ length: n }, () => [25_000, 200_000])
for (let bps = 9000; bps <= 10000; bps++) compare(bps, [])
for (const bps of [9000, 9357, 9500, 9700, 9771, 9800, 9900, 9950, 9990, 9999]) {
  const needed = supportRequired(bps)
  compare(bps, caught(needed - 1))
  compare(bps, caught(needed))
}
for (const options of [
  { stage: "release" }, { killSwitch: true }, { modelValid: false },
  { modelStale: true }, { activeIncident: true }, { psi: 0.25000001 }, { stratumCertified: false },
  { stage: "release", killSwitch: true }, { killSwitch: true, activeIncident: true }, { psi: 0.25 },
]) compare(9900, caught(300), options)

const constant = (ppm: number, n: number, failed: number) =>
  Array.from({ length: n }, (_, i) => ({ riskPpm: ppm, failed: i < failed }))
for (const calibration of [
  undefined, [], constant(0, 100, 10), constant(100000, 100, 10), constant(333333, 3, 1),
  constant(1000000, 100, 100), constant(1000001, 10, 1), constant(-1, 10, 1), constant(0.5, 10, 1),
  [{ riskPpm: 1000000, failed: false }, { riskPpm: 0, failed: true }],
]) compare(9900, caught(268), { calibration })

// These eleven adjustments improve the exact squared error by one ppm².
// Both scaled totals round to the same binary64 value on 65536 samples.
const borderline = constant(500000, 65536, 32768)
for (const [i, d] of [500, -500, 499, -499, 31, -31, 6, -6, 1, -1, 1].entries()) borderline[i].riskPpm += d
assert.deepEqual(brierSkill(borderline), { score: 0, positive: true })
compare(9900, caught(268), { calibration: borderline })
compare(9900, [], { frontier: Array.from({ length: 268 }, () => ({ change: "only", failedUnitRiskPpm: [9000] })) })

let seed = 78034
function random() {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return seed
}
for (let i = 0; i < 64; i++) {
  const risks = Array.from({ length: 300 + random() % 600 }, () =>
    random() % 97 === 0 ? [] : [random() % 1_000_001, (random() % 10) * 100_000])
  compare(9000 + random() % 1001, risks)
}
for (let i = 0; i < 96; i++) {
  const frontier = Array.from({ length: 280 + random() % 350 }, (_, j) => ({
    change: j < 2 ? ["é", "e\u0301"][j] : `id-雪-${random() % 410}`,
    failedUnitRiskPpm: random() % 173 === 0 ? [] : [random() % 1000001, random() % 9001],
  }))
  const calibration = Array.from({ length: 2 + random() % 203 }, () => ({
    riskPpm: random() % 1000001, failed: random() % 13 < 6,
  }))
  compare(9000 + random() % 1001, [], { frontier, calibration })
}
assert(active > 0)
console.log(`Matched Smithers on ${count} calibration inputs (${active} selective) and all stable unit orders, seed 78034.`)
