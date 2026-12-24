// Run from the pinned Smithers checkout with its installed dependencies.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const capabilityRoot = resolve("packages/smithers/flows/capability")
const require = createRequire(join(capabilityRoot, "package.json"))
const Schema: typeof import("effect/Schema") = await import(pathToFileURL(require.resolve("effect/Schema")).href)
const Capability = await import(join(capabilityRoot, "src/Capability.ts"))
const Permission = await import(join(capabilityRoot, "src/Permission.ts"))
const action = await import(join(capabilityRoot, "src/Action.ts"))
const patternAction = await import(join(capabilityRoot, "src/PatternAction.ts"))
const binary = resolve(process.argv[2])
const ruleFromWire = Schema.decodeUnknownSync(Permission.Rule)
const seed = 78539
let state = seed
const roll = (max: number) => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 11) % max
}
const pick = <T>(values: readonly T[]): T => values[roll(values.length)]!
const resources = [
  "", ".", "/", "/a/b", "/a//b", "/a/b/", "a", "./a", "a//b", "a/../b", "*/../b", "a/../../b",
  "a/b/..", "../a", "s/./x", "a/..", "a/../a", "~/./a", "c:/./a", "c:\\a/../b", "npm",
  "npm test", "npmx", "🚀", "🚀\r\n", "abc:443", "雪", "π", "secret/key", "x/../secret/key",
  "secret//key", "secret/key/", "host:8843",
]
const patterns = [
  "*", "**", "??", "?", "", "a*", "a/**", "/a/*", "a?b*", "npm *", "??? *", "🚀*", "*.txt",
  "*/key", "secret/**", "a/*?", ".", "/", "host:*", "*\n", ...resources,
]

for (let sample = 0; sample < 512; sample++) {
  const operation = roll(3) === 0 ? pick(action.Action.literals) : pick(["fs:read", "net:private", "proc:spawn"])
  const cap = { action: operation, resource: pick(resources) }
  const rulesets = Array.from({ length: roll(4) }, () =>
    Array.from({ length: roll(10) }, () => ({
      effect: pick(["allow", "deny", "ask"]),
      pattern: {
        action: roll(3) === 0 ? pick(patternAction.PatternAction.literals) : pick([operation, "*"]),
        resource: roll(4) === 0 ? cap.resource : pick(patterns),
      },
    }))
  )
  const expected = Permission.evaluate(rulesets.map((rules) => rules.map(ruleFromWire)),
    Capability.make(cap.action, cap.resource))
  const input = JSON.stringify({ capability: cap, rulesets })
  const actual = Bun.spawnSync({
    cmd: [binary, "permission", "evaluate", "--json"],
    stdin: Buffer.from(input), stdout: "pipe", stderr: "pipe",
  })
  assert.equal(actual.exitCode, 0, `seed ${seed} sample ${sample} ${actual.stderr.toString()} ${input}`)
  assert.deepEqual(JSON.parse(actual.stdout.toString()), { effect: expected },
    `seed ${seed} sample ${sample} ${input}`)
}

assert.equal(Capability.maxResourceLength, 4096)
assert.equal(Capability.maxMatchWork, 4096 * 4096)
const full = { action: "net:get", resource: "b".repeat(Capability.maxResourceLength) }
const expensive = {
  effect: "deny",
  pattern: { action: "net:get", resource: "*" + "a".repeat(Capability.maxResourceLength - 1) },
}
const cover = { effect: "allow", pattern: { action: "net:get", resource: "**" } }
for (const [count, expected] of [[1, "allow"], [3, "allow"], [5, "deny"]] as const) {
  const rulesets = [[...Array.from({ length: count }, () => expensive), cover]]
  assert.equal(Permission.evaluate(rulesets.map((rules) => rules.map(ruleFromWire)),
    Capability.make(full.action, full.resource)), "allow")
  const actual = Bun.spawnSync({
    cmd: [binary, "permission", "evaluate", "--json"],
    stdin: Buffer.from(JSON.stringify({ capability: full, rulesets })),
    stdout: "pipe", stderr: "pipe",
  })
  assert.equal(actual.exitCode, 0, actual.stderr.toString())
  assert.deepEqual(JSON.parse(actual.stdout.toString()), { effect: expected })
}

console.log(`Matched 512 pinned Smithers permission evaluations with seed ${seed} and checked the per-rule and cumulative budget boundaries.`)
