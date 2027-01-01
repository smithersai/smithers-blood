import { Arbitrary, Effect, Schema } from "effect"
import * as Fuzz from "./src/Fuzz.ts"
import { deepStrictEqual as equal } from "node:assert"

const run = Effect.runPromise
const plain = data => JSON.parse(JSON.stringify(data))
const blood = specs => {
  const proc = Bun.spawnSync([process.argv[2]], {
    stdin: Buffer.from(JSON.stringify(specs)), stdout: "pipe", stderr: "pipe", maxBuffer: 16 * 1024 * 1024,
  })
  if (proc.exitCode !== 0) throw new Error("consumer failed " + proc.stderr.toString())
  return JSON.parse(proc.stdout.toString())
}

const reference = async spec => {
  const { law, executions, minimum, maximum, tuple, size, plateau, max_findings, max_shrinks, min_executions, replay } = spec
  const base = minimum === undefined && maximum === undefined ? Schema.Int
    : minimum === undefined ? Schema.Int.check(Schema.isLessThanOrEqualTo(maximum))
    : maximum === undefined ? Schema.Int.check(Schema.isGreaterThanOrEqualTo(minimum))
    : Schema.Int.check(Schema.isBetween({ minimum, maximum }))
  const scalar = Arbitrary.schema(base)
  const flag = Arbitrary.schema(Schema.Int.check(Schema.isBetween({ minimum: 0, maximum: 1 })))
  const domain = tuple ? Arbitrary.all(Array.from({ length: tuple }, (_, i) =>
    spec.flag && i + 1 === tuple ? flag : scalar)) : scalar
  const seen = []
  const property = value => {
    const values = tuple ? value : [value]
    seen.push(values)
    const n = values[0]
    switch (law) {
      case "threshold": return n < 7
      case "label": return n > 2 ? Effect.fail({ _tag: "Page\n🚏" }) : true
      case "negative": return n > -13
      case "tags": return n > 4 ? Effect.fail({ _tag: "High" }) : n < -7 ? Effect.fail({ _tag: "Low" }) : true
      case "ui": return Effect.gen(function*() {
        const [page, total, flag] = values
        if (flag > 0) yield* Fuzz.observe("enabled")
        if (page >= total) yield* Fuzz.observe("last")
        return flag <= 0 || page < total
      })
      case "score": return Effect.gen(function*() {
        if (n % 2 === 0) yield* Fuzz.observe("even")
        for (let i = 0; i < (n + 10000) % 10; i++) yield* Fuzz.observe("ticks")
        yield* Fuzz.score("largest", n)
        return true
      })
      case "flaky": return seen.length % 2 === 0
      default: {
        const sum = values.reduce((a, b) => a + b, 0)
        return sum + 0 === sum
      }
    }
  }
  const options = {
    executions, seed: spec.seed, plateau, size, replay, maxFindings: max_findings, maxShrinks: max_shrinks,
    minExecutions: min_executions, feedback: [],
    // Model an evaluation which records its sample before using up its unit budget.
    ...(law === "discard" ? { execution: { name: "unit", run: effect => Effect.as(effect, { _tag: "Limited" }) } } : {}),
  }
  const corpus = Fuzz.memoryCorpus()
  for (const item of spec.entries ?? []) await run(corpus.save("law", item))
  const task = spec.persist
    ? Fuzz.runTarget(Fuzz.target(spec.codec ? base : domain, property, {
      id: "law", revision: spec.revision ?? "1",
    }), options).pipe(Effect.provideService(Fuzz.Corpus, corpus))
    : Fuzz.run(domain, property, options)
  const report = await run(task)
  const display = Fuzz.formatReport(report) ?? null
  const entries = await run(corpus.load("law"))
  return plain({ report, display, seen, entries })
}

const tests = [
  { law: "threshold", seed: 1, executions: 64, minimum: 0, maximum: 100 },
  { law: "identity", seed: 1, executions: 100 },
  { law: "score", seed: "試験📚", executions: 250, minimum: -100, maximum: 100 },
  { law: "negative", seed: -5, executions: 60, minimum: -235, maximum: 0 },
  { law: "tags", seed: 4, executions: 30, minimum: -100, maximum: 100, max_findings: 2 },
  { law: "ui", seed: 23, executions: 60, minimum: 0, maximum: 14, tuple: 3 },
  { law: "flaky", seed: "wobbly", executions: 2, max_shrinks: 0 },
  { law: "identity", seed: 0, executions: 60, plateau: 2, min_executions: 18 },
  { law: "identity", seed: 3, executions: 240, tuple: 8, minimum: -10, maximum: 10 },
  { law: "threshold", seed: 61, executions: 100, persist: true, codec: true },
  { law: "threshold", seed: 12, executions: 50, persist: true },
  { law: "ui", seed: 7, executions: 64, tuple: 3, minimum: 0, maximum: 13, persist: true },
  { law: "identity", seed: 88, executions: 90, persist: true },
  { law: "label", seed: "📚", minimum: 0, maximum: 30, executions: 32, persist: true, revision: "line\n雪" },
  { law: "ui", seed: 23, minimum: 0, maximum: 14, tuple: 3, flag: true, executions: 60, persist: true },
  { law: "negative", seed: -42, maximum: -3, executions: 80, persist: true },
  { law: "threshold", seed: 57, minimum: 5, executions: 80, persist: true },
  { law: "identity", seed: 98, minimum: -100, executions: 85, tuple: 5 },
  { law: "identity", seed: "bounds", maximum: 99, executions: 85, tuple: 5 },
  { law: "identity", seed: -9007199254740991, size: 32767, executions: 96 },
  { law: "identity", seed: 9007199254740991, size: 0, tuple: 32, minimum: 0, maximum: 0, executions: 48 },
]

const check = async cases => {
  const actual = blood(cases)
  const reports = []
  for (const [i, spec] of cases.entries()) {
    const expected = await reference(spec)
    reports.push(expected)
    try {
      equal(actual[i].seen, expected.seen)
      equal(actual[i].report, expected.report)
      equal(actual[i].display, expected.display)
      equal(actual[i].entries, expected.entries)
    } catch (error) {
      console.error("discrepancy", i, spec.law, spec.seed, spec.revision,
        JSON.stringify(actual[i].seen.slice(-12)), JSON.stringify(expected.seen.slice(-12)))
      throw error
    }
  }
  console.log(cases.length, "comparisons,", reports.reduce((sum, r) => sum + r.seen.length, 0), "property evaluations")
  return reports
}
const first = await check(tests)


// Replay real tokens emitted by the pinned implementation. Change the law
// or allowed values too, distinguishing a pass from a stale shrink path.
const restarts = []
for (const [i, prior] of first.entries()) {
  const spec = tests[i]
  for (const finding of [...prior.report.findings ?? [], ...prior.report.flaky ?? []]) {
    for (const law of [spec.law, "identity", "tags"]) {
      restarts.push({ ...spec, law, seed: -1, replay: finding.replay, executions: 0 })
    }
    restarts.push({ ...spec, seed: 0, minimum: 0, maximum: 0, replay: finding.replay })
  }
  if (spec.persist) {
    for (const revision of ["1", "2"]) {
      restarts.push({ ...spec, revision, entries: prior.entries, executions: 0 })
      restarts.push({ ...spec, revision, entries: prior.entries, executions: 39, law: "identity" })
    }
  }
}
await check(restarts)

const generated = []
for (let i = 0; i < 60; i++) {
  const seed = i % 2 ? i * 9991 : "plan📖 " + i
  const minimum = [-50, 0, -87, -500, 50, -64][i % 6]
  const maximum = [51, 75, -1, 19, 50, 64][i % 6]
  const tuple = i % 4 === 0 ? 3 : i % 10 === 3 ? 1 : 0
  generated.push({
    seed, minimum, maximum, tuple, size: i * 19, executions: 35 + (i % 7) * 17,
    law: tuple === 3 ? i % 3 ? "identity" : "ui" : ["score", "tags", "negative", "threshold", "score"][i % 5],
    max_findings: i % 2 + 1, max_shrinks: i % 3 ? 100 : 2,
    ...(i % 9 ? {} : { plateau: 2, min_executions: 42 }),
  })
}
generated.push(
  { law: "discard", executions: 4, seed: 3 },
  { law: "identity", executions: 0, seed: -42 },
  { law: "identity", executions: 100, seed: 100, size: 0 },
  { law: "identity", executions: 50, seed: 0, minimum: -2147483648, maximum: 2147483647 },
  { law: "score", executions: 360, seed: "abc", tuple: 3, minimum: 0, maximum: 30, persist: true },
)
await check(generated)

const lowerOnly = []
for (const minimum of [1, 5, 7, 15, 64, 255]) {
  for (const limit of [0, 1, 2, 3, 5, 7, 16, 63, 256]) {
    lowerOnly.push({
      law: "threshold", minimum, seed: 57, executions: 40, max_shrinks: limit,
      ...(minimum > 7 ? { tuple: 2 } : {}),
    })
  }
}
await check(lowerOnly)
