// Trusted adapter only. Guest source is data for CodeMode.execute.
for (const [name, expected] of [
  ["@opencode/codemode", "2.7.0"],
  ["effect", "4.1.0"],
  ["psychoscript", "0.22.0"],
]) {
  const manifest = await Bun.file(new URL(`./node_modules/${name}/package.json`, import.meta.url)).json()
  if (manifest.name !== name || manifest.version !== expected) throw Error("CodeMode dependency version mismatch")
}
const { CodeMode, Tool } = await import("@opencode/codemode")
const { Effect, Schema } = await import("effect")
const request = JSON.parse(await Bun.stdin.text())
const { commit, base, total, selected, excluded } = request.report
const fields = {
  file: Schema.String,
  project: Schema.String,
  distance: Schema.Int,
  score: Schema.Number,
  reason: Schema.String,
}
const row = Schema.Struct(fields)
const summary = Tool.make({
  description: "Return the revision and counts for the supplied CI test plan.",
  input: Schema.Struct({}),
  output: Schema.Struct({ commit: Schema.String, base: Schema.String, total: Schema.Int, selected: Schema.Int }),
  execute: () => Effect.succeed({ commit, base, total, selected: selected.length }),
})
const page = (rows, label) => Tool.make({
  description: "Return " + label + " tests in report order. Offset starts at zero. Limit defaults to 50 and cannot exceed 100.",
  input: Schema.Struct({
    offset: Schema.optionalKey(Schema.Int.check(Schema.isGreaterThanOrEqualTo(0))),
    limit: Schema.optionalKey(Schema.Int.check(Schema.isGreaterThanOrEqualTo(1), Schema.isLessThanOrEqualTo(100))),
  }),
  output: Schema.Array(row),
  execute: ({ offset = 0, limit = 50 }) => Effect.succeed(rows.slice(offset, offset + limit)),
})
const explain = Tool.make({
  description: "Look up one exact repository-relative test file. Return its recorded decision and reason or null if unavailable.",
  input: Schema.Struct({ file: Schema.String }),
  output: Schema.NullOr(Schema.Struct({ ...fields, run: Schema.Boolean })),
  execute: ({ file }) => {
    const match = selected.find(row => row.file === file)
    if (match) return Effect.succeed({ ...match, run: true })
    const skip = excluded?.find(row => row.file === file)
    return Effect.succeed(skip ? { ...skip, run: false } : null)
  },
})
// The host omits excluded rows before dispatch unless explicitly requested.
const ci = { summary, selected: page(selected, "selected"), explain }
if (excluded !== undefined) ci.excluded = page(excluded, "excluded")
const runtime = CodeMode.make({
  tools: { ci },
  limits: { timeoutMs: 2000, maxToolCalls: 32, maxOutputBytes: 65536 },
})
const result = await Effect.runPromise(runtime.execute(request.code))
const json = JSON.stringify(result)
if (Buffer.byteLength(json) > 262144) throw Error("CodeMode response exceeded transport limit")
process.stdout.write(json)
