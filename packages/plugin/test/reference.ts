// Run the original implementation offline. This driver never evaluates a
// manifest as code. Only pinned Smithers modules and the native test binary run.
import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const root = resolve(process.argv[2])
const program = resolve(process.argv[3])
const source = (name: string) => resolve(root, name)
const pinned = [
  "src/Bind.ts",
  "src/Config.ts",
  "src/Contribution.ts",
  "src/Hooks.ts",
  "src/Kernel.ts",
  "src/Keys.ts",
  "src/Load.ts",
  "src/Manifest.ts",
  "src/Plugin.ts",
  "src/PluginError.ts",
  "src/Plugins.ts",
  "src/Resolve.ts",
  "src/When.ts",
  "src/JsonSchema.ts",
  "src/internal/Boundary.ts",
  "src/internal/patterns.ts",
  "src/internal/Instrument.ts",
  "src/internal/mergePluginLayers.ts",
  "src/internal/snapshotCacheEnvironment.ts",
  "src/internal/path.ts",
  "test/fixtures/queue.plugin.json",
  "test/support/hostFacts.ts",
  "../registry/src/Pack.ts",
  "../registry/src/Descriptor.ts",
  "../registry/src/RegistryError.ts"
]
const hash = createHash("sha256")
for (const path of pinned) hash.update(readFileSync(source(path)))
assert.equal(hash.digest("hex"), "786712a2ee96951a88125b47b426725c0b0ed5067ff1df9aa022f858f8ca13c1", "expected ab9230be5")
const [Load, Kernel, When, Keys, Bind, fixtures, { Effect, Result }] = await Promise.all([
  import(source("src/Load.ts")), import(source("src/Kernel.ts")), import(source("src/When.ts")),
  import(source("src/Keys.ts")), import(source("src/Bind.ts")), import(source("test/support/hostFacts.ts")),
  import(Bun.resolveSync("effect", root)),
])

const { host, queueManifest, minimal, runAnswer, appNavigate, waits } = fixtures
const tiers = ["built-in", "repository", "personal"]
const queue = { manifest: queueManifest(), tier: tiers[0] }
const groups: any[][] = [[queue], [{ ...queue, tier: "repository" }]]
for (const mutate of [
  (m) => { m.contributes.commands[0].args.to = false },
  (m) => { m.contributes.commands[0].args.to = "$item.id" },
  (m) => { m.contributes.views[0].events[0].args.value = "$item.options[$event.missing]" },
  (m) => { m.contributes.views[0].minimum = "guest" },
  (m) => { m.contributes.views[0].reads = ["core/absent"] },
  (m) => { m.contributes.keybindings[1].key = "1" },
  (m) => { m.contributes.keybindings[1].when = "focus.input" },
  (m) => { m.$defs.Option.properties.index.maximum = 7 },
  (m) => { m.$defs.Option.properties.token = { type: "string" } },
  (m) => { m.$defs.Note = { $ref: "#/$defs/Note" } },
  (m) => { m.$defs.Option.unknown = true },
  (m) => { m.contributes.slots[0].when = "!item.options || focus.input" },
  (m) => { m.contributes.views[0].events.push({ name: "next", local: true }) },
  (m) => { m.contributes.views[0].events[0].args.value = { arbitrary: 1 } },
  (m) => { m.contributes.commands[0].flow = "missing/foo" },
  (m) => { m.contributes.commands[0].id = "core/denied" },
]) {
  const row = structuredClone(queue)
  mutate(row.manifest)
  groups.push([row])
}

// Deterministically generate missing dependencies, cycles, priority ties,
// withheld identities, unmet versions and several independent components.
let seed = 0x13b57311
const draw = (n: number) => ((seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) >>> 8) % n
const versions = ["1.0.0", "0.2.3", "0.0.7", "1.2.9", "2.0.0"]
const ranges = ["^1", ">=0", "~1", "0 - 1.2", "^0.2", "1.0.x", "*", ">= 1 < 3", ">1.1", "=1.2", "^0.0.7", "1-beta"]
for (let sample = 0; sample < 96; sample++) {
  const group: any[] = []
  for (let i = 0; i < 9; i++) {
    const id = "p" + (draw(12) === 0 ? draw(9) : i)
    const plugins: Record<string, string> = {}
    for (let j = draw(4); j > 0; j--) plugins["p" + draw(10)] = ranges[draw(ranges.length)]
    const api = draw(7) === 0 ? ranges[draw(ranges.length)] : "*"
    group.push({
      tier: tiers[draw(3)],
      manifest: minimal(id, { version: versions[draw(versions.length)], requires: { api, plugins } }),
    })
  }
  groups.push(group)
}

const catalogs = Array.from({ length: 20 }, (_, rotation) =>
  Array.from({ length: 9 }, (_, index) => {
    const order = ["pre", "normal", "post"]
    const id = (index + rotation) % 9
    return {
      name: (id % 4 === 0 ? "reject" : "雨@%") + id,
      version: "v@" + id,
      enforce: order[Math.floor(id / 3)],
      apply: rotation % 2 && id === 2 ? "harness" : "always",
      hooks: [{ name: "config", order: order[id % 3] }, { name: "configResolved", order: order[draw(3)] }],
    }
  }))
const keys = ["mod+enter", "g q", "x", "mod+digit", "ctrl+alt+shift+/", "?", "[", "]", "f20", "mod+mod+s", "", "x  y", "1 2 3"]
const clauses = ["view==queue/queue", "!focus.input", "item.question", "item.approval", "item.id", "!item.name",
  "item.options", "!view == queue/nav", "view == /app", "!!focus.input", "", "item.zz", "item.toString"]
const conditions = ["", "  ", ...clauses.flatMap(a => clauses.map(b => a + " && " + b))]
const bindings = ["$item", "$event", "$key", "$item.id", "$item.options[000001]", "$item.options[$event.i]",
  "$event.i", "$key.index", "$item.options[-1]", "$item.missing", "$item.constructor", "$event.i.x", "$key.x",
  "$item.a.b.c.d.e", "$x", "$", "literal", "$item.name"].map(value => ({ nested: [{ value }] }))

const req = { answer: runAnswer.payload, navigate: appNavigate.payload, waits, groups, catalogs, keys, conditions, bindings }
const native = () => {
  const p = spawnSync(program, [], { input: JSON.stringify(req), env: { BLOOD_JOBS: "1" }, timeout: 30000,
    encoding: "utf8", maxBuffer: 4 << 20 })
  assert.equal(p.status, 0, p.stderr + String(p.error ?? ""))
  return JSON.parse(p.stdout)
}
const result = native()
assert.deepEqual(native(), result, "replay across processes")
const envelope = (loaded: any) => ({
  // Compare the JSON wire. Smithers admits nested records with a null prototype.
  contributions: JSON.parse(JSON.stringify(loaded.contributions)),
  refused: loaded.refused.map(({ plugin, reason, path }) => [plugin, reason, path]),
})
assert.equal(result.groups.length, groups.length)
for (const [index, batch] of groups.entries()) {
  const expected = await Effect.runPromise(Load.load(host(), batch))
  assert.deepEqual(envelope(result.groups[index]), envelope(expected), "loader batch " + index)
}

const optional = (parsed: any) => Result.isFailure(parsed) ? null : parsed.success
assert.deepEqual(result.keys, keys.map(key => optional(Keys.parse(key))))
const item = { question: true, approval: false, options: ["a", "雪"], id: 0, name: "é" }
assert.deepEqual(result.conditions, conditions.map(text => {
  const when = optional(When.parse(text))
  return when && When.evaluate(when, { item, view: "queue/queue", focusInput: false })
}))
assert.deepEqual(result.bindings, bindings.map(args => optional(Bind.bind(args, { item, event: { i: 1 }, key: { index: 3 } }))))
for (const [index, declarations] of catalogs.entries()) {
  const plugins = declarations.map(plugin => ({
    name: plugin.name,
    version: plugin.version,
    enforce: plugin.enforce === "normal" ? undefined : plugin.enforce,
    apply: plugin.apply === "always" ? undefined : plugin.apply,
    hooks: Object.fromEntries(plugin.hooks.map(({ name, order }) => [name, {
      order: order === "normal" ? undefined : order,
      handler: name === "config"
        ? (c: any) => Effect.succeed({ last: plugin.name, trail: (c.trail ?? "") + "/" + plugin.name })
        : () => plugin.name.startsWith("reject") ? Effect.fail("refused") : Effect.void,
    }])),
  }))
  const kernel = await Effect.runPromise(Kernel.make(plugins, {}, { cacheEnvironment: { layers: ["host@1"], capabilities: {} } }))
  assert.deepEqual(result.catalogs[index], {
    plugins: kernel.plugins.resolved.plugins.map(p => p.name),
    config: kernel.config,
    observers: kernel.observerErrors.map(error => error.plugin),
    order: kernel.plugins.handlers("config").map(handler => handler.plugin),
    layers: kernel.plugins.resolved.cacheEnvironment.layers,
  })
}
console.log("ab9230be5 matched, including replay:", { loads: groups.length, catalogs: catalogs.length,
  keys: keys.length, conditions: conditions.length, bindings: bindings.length })

// Check the leaf contract directly, independently from Load's refusals.
const pack = await import(source("../registry/src/Pack.ts"))
const runtimeVersions = ["0", "0.0.0", "0.0.1", "0.1", "0.2.1-alpha", "1.0", "1.2.0", "01.02.3", "1.3", "2.1.7+meta", "2.99.0", "3.0", "0.1.0-rc+build", "bad", "v1"]
const bounds = ["0", "0.0", "0.0.1", "0.1", "0.2.0", "1", "1.2", "1.2.3", "2.1-beta", "2.1.7+build", "3", "0.1.0-rc+meta"]
const specs = ["*", "1.0 - 2", "0 - 0.2", ">=1 <2.1", " > 1.0　<= 3 ", "1.x", "1 || 2", "", "==0", "1 - ", "<1=>2"]
for (const op of ["", "=", ">=", "<=", ">", "<", "^", "~"]) {
  for (const bound of bounds) specs.push(op + bound, op + " " + bound)
}
const matrix = specs.flatMap(range => runtimeVersions.map(version => pack.compatible(range, version) ? "1" : "0"))
const matrixHash = createHash("sha256").update(matrix.join("")).digest("hex")
console.log("Pack.compatible", matrix.length, matrixHash)
const matrixTest = readFileSync(new URL("../../registry/src/compatibility_tests.blood", import.meta.url), "utf8")
assert(matrixTest.includes(matrixHash), "native compatibility fixture changed")
