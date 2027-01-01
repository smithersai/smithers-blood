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
const { commit, base, total, selected } = request.report
const row = Schema.Struct({
  file: Schema.String,
  project: Schema.String,
  distance: Schema.Int,
  score: Schema.Number,
  reason: Schema.String,
})
const summary = Tool.make({
  description: "Return the revision and counts for the supplied CI test plan.",
  input: Schema.Struct({}),
  output: Schema.Struct({ commit: Schema.String, base: Schema.String, total: Schema.Int, selected: Schema.Int }),
  execute: () => Effect.succeed({ commit, base, total, selected: selected.length }),
})
const page = Tool.make({
  description: "Return selected tests in report order. Offset starts at zero. Limit defaults to 50 and cannot exceed 100.",
  input: Schema.Struct({
    offset: Schema.optionalKey(Schema.Int.check(Schema.isGreaterThanOrEqualTo(0))),
    limit: Schema.optionalKey(Schema.Int.check(Schema.isGreaterThanOrEqualTo(1), Schema.isLessThanOrEqualTo(100))),
  }),
  output: Schema.Array(row),
  execute: ({ offset = 0, limit = 50 }) => Effect.succeed(selected.slice(offset, offset + limit)),
})
const runtime = CodeMode.make({
  tools: { ci: { summary, selected: page } },
  limits: { timeoutMs: 2000, maxToolCalls: 32, maxOutputBytes: 65536 },
})
const result = await Effect.runPromise(runtime.execute(request.code))
const json = JSON.stringify(result)
if (Buffer.byteLength(json) > 262144) throw Error("CodeMode response exceeded transport limit")
process.stdout.write(json)
