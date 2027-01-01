
// Pure synthetic inputs. A path in the oracle is an in-memory content label.
const sha = text => new Bun.CryptoHasher("sha256").update(text).digest("hex")
const sorted = value => {
  if (Array.isArray(value)) return value.map(sorted)
  if (value === null || typeof value !== "object") return value
  return Object.fromEntries(Object.keys(value).sort().map(k => [k, sorted(value[k])]))
}
let seed = 781943
const pick = choices => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return choices[Math.floor(seed * choices.length / 4294967296)]
}
const coin = () => pick([false, true])
const entry = (id, state, fields = {}) => ({kind: "instance", id, state, ...fields})
const grade = () => pick(["resolved", "unresolved", "resolved", "empty patch", "eval error"])
const cost = () => ({
  frames: pick([0, 12, 19, 20, 21, 56]),
  spanMillis: pick([0, 500, 1499, 1500, 31055]),
  ...pick([{usd: 0.007}, {totalUsd: 0.989, usd: 5}, {usd: 0.5}, {usd: 1.01},
           {usd: 0}, {usd: 1}, {usd: 0.1, unknown: true}, {totalUsd: null, usd: 2}, {}, {usd: -1}]),
  usage: {inputTokens: 120, outputTokens: pick([0,12]), reasoningTokens: 2, cachedInputTokens: 64},
})
function ledger(ids, subject, index) {
  const rows = [{kind:"header", subject, at:0}, {kind:"note", message:"synthetic"}]
  for (const [j, id] of ids.entries()) {
    if (index < 5) {
      if (index === 1 && subject === "current" && j >= 8) break
      rows.push(entry(id, "graded", {
        verdict: index === 3 && j === 0 && subject === "current" ? "unresolved" : "resolved",
        wallSeconds: 160, cost: {frames:20, usd:index === 4 ? 0.5 : 0.25, spanMillis:4500}
      }))
      continue
    }
    if (subject === "current" && !coin() && !coin()) continue
    if (j === 2 && coin()) rows.push({kind:"header", subject})
    if (coin()) {
      rows.push(entry(id, "ran", {cost:cost(), wallSeconds:33}))
      rows.push(entry(id, "pulled"))
    }
    if (coin()) rows.push(entry(id, "ran", {cost:cost(), wallSeconds:pick([0,1.5,308])}))
    const state = subject === "base" ? "graded" : pick(["graded","graded","graded","ran","failed","pulled"])
    rows.push(entry(id, state, {
      ...(state === "graded" ? {verdict:grade()} : {}),
      ...(coin() ? {cost:cost()} : {}), ...(coin() ? {wallSeconds:pick([12,71,7200,7201])} : {})
    }))
    if (state === "graded" && coin()) rows.push(entry(id, "cleaned"))
    if (state === "graded" && coin()) rows.push(entry(id, "graded", {verdict:grade(),regrade:"fixture"}))
    if (state === "graded" && coin() && coin()) rows.push(entry(id, "graded", {cost:null,verdict:grade()}))
  }
  if (index % 19 === 0 && index >= 5) rows.splice(1, 0, "bad line")
  let raw = rows.map(row => typeof row === "string" ? row : JSON.stringify(row)).join(index % 2 ? "\r\n" : "\n")
  if (index % 3 !== 0) raw += "\n"
  if (index % 17 === 0 && index >= 5) raw += "\n{"
  return raw
}
function identity(path) {
  const data = read(path)
  const text = inputs.get(path)
  return {
    sha256:sha(text), bytes:new TextEncoder().encode(text).length, rowCount:data.rowCount,
    notes:data.notes.length, subjects:data.headers.map(v => v.subject), unboundRows:0,
    torn:data.torn, malformed:data.malformed.map(m => m.line),
  }
}
const fields = [
  "total", "graded", "resolved", "unresolved", "emptyPatch", "evalErrors", "failed", "inFlight", "remaining",
  "rate", "scoredGraded", "scoredResolved", "scoredRate", "excluded", "rateExcludingRigFaults", "spentUsd",
  "unknownAttempts", "meanUsd", "projectedUsd", "attempts", "retried", "tokens", "wallTotalSeconds",
  "meanWallSeconds", "torn", "sessions",
]
function waveRows(i, ids) {
  if (i === 0) return []
  return ids.map((instanceId, j) => ({
    instanceId,
    quality: { verdict: grade() },
    speed: {
      wallClockSeconds: pick([0, 1.5, 19, undefined]),
      journalSeconds: pick([0, 2, 48, undefined]),
      perCallLatency: i % 2 === 0 ? "unavailable" : pick(["unavailable", "journaled"]),
    },
    cost: {
      inputTokens: pick([0, 130, 800]), outputTokens: pick([0, 51]), usd:pick([0.023456, 0.00001, undefined]),
      jevCellCalls: 1, jevBrakeReadings: 3, jevSupervisorReadings: j, jevGateReadings: j % 2,
      jevInputTokens: j * 7, jevOutputTokens: j * 2, jevUsd:pick([0, 0.011156, undefined]),
      jevInterrupted: j % 3, supervisorUnjudged: {interrupted: j % 3, other: 1},
      supervisorMemoryFailures: j % 4, totalUsd: pick([0.1549, 1.00005, 0, undefined]),
    },
    ...(coin() ? {baseline:{verdict:grade(), seconds:pick([1,0,undefined]), tokens:pick([23,undefined]),
                   usd:pick([0.00256, 0.5, undefined])}} : {}),
    subject: i % 6 === 0 ? undefined : i % 6 === 1 && j === 0 ? undefined :
      i % 6 === 2 && j === 0 ? "variant" : "sample",
  }))
}
const cases = []
for (let i = 0; i < 96; i++) {
  inputs.clear()
  EXCLUDED.clear()
  const ids = i < 5 ? Array.from({length:45}, (_, j) => "sample-"+j) :
    ["α", "😀", "\uE000", "sim-2", "sim-10", "é", "e\u0301", "🦊", "a"]
  const baseline = ledger(ids, "base", i)
  const rerun = ledger([...ids].reverse(), "current", i)
  const baselinePath = "sha256:" + sha(baseline)
  const rerunPath = "sha256:" + sha(rerun)
  inputs.set(baselinePath, baseline)
  inputs.set(rerunPath, rerun)
  const exclusions = i === 2 || (i >= 5 && coin()) ? [ids[2],ids[0]].map(id =>
    ({id, cause:"synthetic rig exclusion", reportedIn:"fixture"})) : []
  for (const {id, ...why} of exclusions) EXCLUDED.set(id, why)
  const report = fullReport({manifest:rerunPath, total:ids.length, now:0})
  const policy = {
    baseline: {subject:"base",sha256:sha(baseline)}, rerun: {subject:"current",sha256:sha(rerun)},
    population: ids, exclusions,
    targets: {resolved:Math.min(33,ids.length-exclusions.length), totalUsd:15,wallMinutes:120,instanceUsd:1,instanceFrames:20}
  }
  const normalized = {...policy,population:[...ids].sort(),exclusions:[...exclusions].sort((a,b) => a.id < b.id ? -1 : 1)}
  const wave = waveRows(i,ids)
  const stamp = i % 6 === 3 ? "different" : i % 6 === 4 ? undefined : "sample"
  cases.push({
    input: {baseline,rerun,policy,wave,stamp},
    expected: {
      baseline:identity(baselinePath),rerun:identity(rerunPath),
      wave:waveOf(wave,stamp),
      comparison:compareRuns({baselinePath,rerunPath}),
      arms:compareArms({manifestPath:baselinePath,codexManifestPath:rerunPath}),
      summary:Object.fromEntries(fields.map(key => [key,report[key]])),
      policySha256:sha("smithers/eval-swebench/policy/v1\n"+JSON.stringify(sorted(normalized))),
    },
  })
}
console.log(JSON.stringify(cases))
