// Run from the pinned Smithers source with bun --preload vibelang/bun.
import { Database } from "bun:sqlite"
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "plan-store/package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Option: typeof import("effect/Option") = await import(url("effect/Option"))
const Layer: typeof import("effect/Layer") = await import(url("effect/Layer"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const Plan = await import(join(flows, "plan/src/Plan.ts"))
const PlanDiff = await import(join(flows, "plan/src/PlanDiff.ts"))
const KeyMaterial = await import(join(flows, "plan/src/KeyMaterial.ts"))
const PlanStore = await import(join(flows, "plan-store/src/PlanStore.ts"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const DurableWriter = await import(join(flows, "database/src/DurableWriter.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-persisted-plan-upstream-"))
const wire = (value: unknown) => JSON.parse(JSON.stringify(value))
const seed = 79229
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 12
}
const draft = (id: string, n: number, inputs: unknown[], kind = "sealed") => ({
  id,
  kind: n % 3 === 1 ? "agent" : n % 3 === 0 ? "merge" : "step",
  priority: n - 8,
  conflictStrategy: ["serialize", "lane", "fail"][n % 3],
  runtimeStrategy: n % 2 ? "stop-merge" : "delay-rebase",
  effects: { reads: [], writes: [], ...(n % 2 ? { removes: [] } : {}), boundaryMode: n % 2 ? "hard" : "expected" },
  material: {
    version: KeyMaterial.version, kind, body: { n, text: "時計🚀" }, inputs,
    ...(n % 2 ? { nondeterministic: true } : {}),
    layers: ["two", "one", "two"], capabilities: ["read", "read", "clock"], placement: { host: "test" },
  },
})

try {
  const filename = join(scratch, "state.sqlite")
  const database = BunDatabase.layer({ filename, settings: {} })
  const storeLayer = PlanStore.layer.pipe(Layer.provide(DurableWriter.layer()), Layer.provide(database))
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(database)))
  const invoke = (args: Array<string>, input?: unknown, expected?: string) => {
    const process = Bun.spawnSync([binary, ...args], {
      stdin: input === undefined ? undefined : Buffer.from(JSON.stringify(input)),
    })
    if (expected !== undefined) {
      assert.equal(process.exitCode, 1, process.stderr.toString())
      assert.equal(process.stdout.toString(), "")
      assert.equal(process.stderr.toString().trim().split(" ")[0], expected)
      return
    }
    assert.equal(process.exitCode, 0, process.stderr.toString())
    assert.equal(process.stderr.toString(), "")
    return JSON.parse(process.stdout.toString())
  }
  const get = (id: string, error?: string) => invoke(["plan", "get", id, "--state", filename, "--json"], undefined, error)
  assert.equal(get("absent"), null)

  for (let index = 0; index < 32; index++) {
    const flow = "interop-plan/雪"
    const root = `root/${index}`
    const child = `child/${index}`
    const source = { planId: `native-plan-${index}`, flow, nodes: [
      draft(child, sample() % 19, [
        { _tag: "Ref", from: root, path: ["value", "字"] },
        { _tag: "Pending", from: root },
        { _tag: "Ref", from: root, path: [] },
      ], index % 2 ? "irreversible" : "compensable"),
      draft(root, sample() % 19, [
        { _tag: "Literal", value: null },
        { _tag: "Literal", value: { 津: [1, false, "雪"] } },
        { _tag: "Literal" },
      ]),
    ] }
    const extension = [draft("late", sample() % 19, [{ _tag: "Pending", from: child }])]
    const { base, plan } = await Effect.runPromise(Effect.gen(function*() {
      const store = yield* PlanStore.PlanStore
      const base = yield* Plan.compile(source)
      assert.deepEqual(yield* store.record(base, 1), { _tag: "Recorded" })
      const advanced = yield* Plan.append(base, extension)
      yield* store.append(advanced)
      return { base, plan: Option.getOrThrow(yield* store.get(base.planId)) }
    }).pipe(Effect.provide(storeLayer), Effect.provide(NodeCrypto.layer)))

    const expected = wire(plan)
    const compiled = invoke(["plan", "compile"], wire(source))
    assert.deepEqual(compiled, wire(base))
    assert.deepEqual(invoke(["plan", "elaborate"], { plan: compiled, nodes: wire(extension) }), expected)
    assert.deepEqual(invoke(["plan", "verify"], expected), expected)
    assert.deepEqual(get(plan.planId), expected)
    const corrupt = wire(plan)
    corrupt.nodes[0].material.body.n += 1
    invoke(["plan", "verify"], corrupt, "invalid_plan")
    if (index === 0) {
      const altered = wire(plan)
      altered.nodes[1].dependsOn = []
      invoke(["plan", "verify"], altered, "invalid_plan")
      altered.nodes[1].dependsOn = [root]
      altered.nodes[1].material.inputs[0].path = null
      invoke(["plan", "verify"], altered, "invalid_plan")

      const sql = new Database(filename)
      try {
        sql.query("INSERT INTO flows_plan_edges (plan_id, from_node, to_node) VALUES (?, ?, ?)").run(plan.planId, root, "late")
        assert.deepEqual(get(plan.planId), expected)
        sql.run("DROP TRIGGER flows_plan_nodes_append_only")
        sql.query("UPDATE flows_plan_nodes SET key_digest=? WHERE plan_id=? AND ordinal=0").run(plan.digest, plan.planId)
        get(plan.planId, "decode_failed")
      } finally {
        sql.close()
      }
    }
  }

  const nativeDatabase = join(scratch, "native-origin.sqlite")
  const fresh = BunDatabase.layer({ filename: nativeDatabase, settings: {} })
  const freshStore = PlanStore.layer.pipe(Layer.provide(DurableWriter.layer()), Layer.provide(fresh))
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(fresh)))
  const make = (id: string) => Effect.runPromise(Plan.compile({ planId: id, flow: "MigrationWorkflow", nodes: [] }).pipe(
    Effect.provide(NodeCrypto.layer),
  ))
  const origin = await make("native-origin")
  const grown = await Effect.runPromise(Plan.append(origin, [draft("first", 1, [])]).pipe(Effect.provide(NodeCrypto.layer)))
  const command = (verb: string, input: unknown) => invoke(["plan", verb, "--state", nativeDatabase, "--json"], input)
  assert.deepEqual(command("record", { plan: origin, createdAtMs: 30 }), { _tag: "Recorded" })
  assert.deepEqual(command("append", grown), { _tag: "Appended", generation: 1, digest: grown.digest })
  const nativeRecord = await Effect.runPromise(Effect.gen(function*() {
    const store = yield* PlanStore.PlanStore
    assert.deepEqual(wire(Option.getOrThrow(yield* store.get(origin.planId))), wire(grown))
    assert.deepEqual(yield* store.record(origin, 60), { _tag: "ExistingSame" })
    const second = yield* Plan.append(grown, [draft("imported", 2, [{ _tag: "Pending", from: "first" }])])
    yield* store.append(second)
    return second
  }).pipe(Effect.provide(freshStore), Effect.provide(NodeCrypto.layer)))
  assert.deepEqual(invoke(["plan", "get", origin.planId, "--state", nativeDatabase, "--json"]), wire(nativeRecord))
  assert.deepEqual(command("record", { plan: origin, createdAtMs: 60 }), { _tag: "ExistingSame" })

  const byFile = (id: string, reads: string[], writes: string[], removes: string[] = [], strategy = "serialize") => ({
    ...draft(id, 0, []), effects: { reads, writes, removes, boundaryMode: "hard" }, conflictStrategy: strategy,
  })
  const conflictFixtures = [
    [byFile("first", [], ["Dir\\File"]), byFile("second", [], ["dir/file"]), byFile("reader", ["DIR/FILE"], [])],
    [byFile("first", [], ["src/file"], [], "lane"), byFile("second", [], ["SRC/FILE"])],
    [byFile("literal", [], ["src/*"]), byFile("direct", ["src/file"], ["src/file"])],
    [byFile("reader", ["work/result"], []), byFile("remover", [], [], ["work/result"])],
    [byFile("literal", [], ["tree"]), byFile("child", ["tree/leaf"], ["tree/leaf"])],
    [byFile("old", ["version"], []), {
      ...byFile("new", [], ["version"]),
      material: { ...draft("new", 0, []).material, inputs: [{ _tag: "Pending", from: "old" }] },
    }],
  ]
  for (let index = 0; index < conflictFixtures.length; index++) {
    const request = { planId: `effectful-${index}`, flow: "LiteralEffects", nodes: conflictFixtures[index] }
    const expected = await Effect.runPromise(Plan.compile(request).pipe(Effect.provide(NodeCrypto.layer)))
    const actual = invoke(["plan", "compile"], wire(request))
    assert.deepEqual(actual, wire(expected))
    assert.deepEqual(invoke(["plan", "verify"], actual), wire(expected))
  }
  const beforeAppend = { planId: "effectful-generation", flow: "LiteralEffects", nodes: [byFile("old", [], ["out"])] }
  const appendedWriter = [byFile("new", [], ["OUT"])]
  const prefix = await Effect.runPromise(Plan.compile(beforeAppend).pipe(Effect.provide(NodeCrypto.layer)))
  const successor = await Effect.runPromise(Plan.append(prefix, appendedWriter).pipe(Effect.provide(NodeCrypto.layer)))
  assert.deepEqual(invoke(["plan", "elaborate"], { plan: wire(prefix), nodes: appendedWriter }), wire(successor))

  const glob = (include: string[], exclude: string[] = []) => ({ _tag: "Glob", include, exclude })
  const tree = (path: string) => ({ _tag: "TreeArtifact", path })
  const group = (name: string, entries: unknown[]) => ({ _tag: "Filegroup", name, entries })
  const structured = (id: string, reads: unknown[], writes: unknown[], removes: string[] = []) => ({
    ...draft(id, 0, []), effects: { reads, writes, removes, boundaryMode: "hard" },
  })
  const declarations = [
    [structured("reader", [group("sources", [glob(["src/**/result", "src/*.ts"], ["src/skip.ts"])])], []),
      structured("root", [], ["SRC"]), structured("writer", [], ["SRC/skip.ts"])],
    [structured("tree", [], [group("out", [tree("artifact"), "metadata"])]),
      structured("descendant", [], ["ARTIFACT/sub/leaf"]), structured("reader", ["ARTIFACT/sub/leaf"], [])],
    [structured("a", [], [tree("tree")]), structured("b", [], [tree("tree/nested")]),
      structured("other", [], [tree("treehouse")])],
    [structured("glob", [], [glob(["src/**/*.h"], ["src/test/**"])]),
      structured("removes", [], [], ["SRC/test/nested/self.h"])],
    [structured("globs", [], [glob(["one/**"])]), structured("second", [], [glob(["two/**"])])],
  ]
  for (let index = 0; index < declarations.length; index++) {
    const request = { planId: `structured-${index}`, flow: "StructuredEffects", nodes: declarations[index] }
    const expected = await Effect.runPromise(Plan.compile(request).pipe(Effect.provide(NodeCrypto.layer)))
    const actual = invoke(["plan", "compile"], wire(request))
    assert.deepEqual(actual, wire(expected))
    assert.deepEqual(invoke(["plan", "verify"], actual), wire(expected))
  }
  const layerNames = ["e\u0301", "é", "𐐨", "\ue000", "z"]
  const mixed = {
    planId: "unicode-effects", flow: "Unicode/雪", nodes: [
      { ...structured("writer", [], ["Fichiers\\Straße/é"]), material: {
        ...draft("writer", 3, []).material, layers: layerNames, capabilities: ["cafe\u0301", "café", "𐐀", "\ue000"],
      } },
      structured("reader", [glob(["fichiers/STRASSE/e\u0301"])], []),
      structured("tree", [], [tree("Kelvin")]),
      structured("descendant", ["KELVIN/value"], []),
    ],
  }
  const unicode = await Effect.runPromise(Plan.compile(mixed).pipe(Effect.provide(NodeCrypto.layer)))
  const nativeUnicode = invoke(["plan", "compile"], mixed)
  assert.deepEqual(nativeUnicode, wire(unicode))
  assert.deepEqual(invoke(["plan", "verify"], nativeUnicode), wire(unicode))

  const compileDiff = (planId: string, nodes: Array<ReturnType<typeof draft>>) =>
    Effect.runPromise(Plan.compile({ planId, flow: "Diff/雪", nodes }).pipe(Effect.provide(NodeCrypto.layer)))
  const references = [
    { _tag: "Pending", from: "a" }, { _tag: "Ref", from: "b", path: ["value"] },
  ]
  const original = await compileDiff("diff-prior", [
    draft("a", 0, []), draft("b", 1, []), draft("reserve", 1, []), draft("same-key", 1, []),
    draft("downstream", 6, references), draft("obsolete", 5, []),
  ])
  const exchanged = await compileDiff("diff-next", [
    draft("shifted", 1, []), draft("reserve", 1, []), draft("a", 1, []), draft("b", 0, []),
    draft("downstream", 6, references), draft("added", 2, []),
  ])
  const compare = (previous: Awaited<ReturnType<typeof compileDiff>>, next: typeof previous) => {
    const result = invoke(["plan", "diff"], wire({ previous, next }))
    assert.deepEqual(result, wire(PlanDiff.diff(previous, next)))
    return result
  }
  assert.deepEqual(compare(original, exchanged).rekeyed[0].changed, ["input[0]", "input[1]"])
  for (let index = 0; index < 32; index++) {
    const inputs = () => Array.from({ length: 7 }, (_, pos) => {
      const id = `candidate/${pos}`
      const n = sample() % 7
      const literal = (sample() % 3) === 0 ? [{ _tag: "Literal", value: n }] : []
      return draft(id, n, literal)
    })
    const previous = await compileDiff(`diff-${index}-old`, inputs().slice(0, (sample() % 7) + 1))
    const next = await compileDiff(`diff-${index}-new`, inputs().slice(sample() % 5).reverse())
    compare(previous, next)
  }

  console.log(`Matched 32 pinned compile and elaboration results, 13 literal, structured, and Unicode file-effect plans, 33 keyed plan diffs, and bidirectional plan writes with seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
