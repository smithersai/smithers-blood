// Run from the pinned Smithers checkout after installing its dependencies.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const root = resolve("packages/smithers")
const require = createRequire(join(root, "agent/chain/package.json"))
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Schema: typeof import("effect/Schema") = await import(pathToFileURL(require.resolve("effect/Schema")).href)
const Option: typeof import("effect/Option") = await import(pathToFileURL(require.resolve("effect/Option")).href)
const Authorize = await import(join(root, "agent/chain/src/Authorize.ts"))
const Permission = await import(join(root, "flows/capability/src/Permission.ts"))
const ruleFromWire = Schema.decodeUnknownSync(Permission.Rule)
const binary = resolve(process.argv[2])
const seed = 78617
let state = seed
const roll = (max: number) => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 11) % max
}
const pick = <T>(values: readonly T[]): T => values[roll(values.length)]!
const claims = [
  "*", "*:**", "*:", "fs:read", "fs:*", "fs:read:", "fs:read:.", "fs:read:src/x", "fs:read:src/**",
  "fs:read:src/../x", "fs:read:*/../x", "fs:read:/src/../x", "fs:read:src//x", "fs:read:./src",
  "fs:read:./src/**", "fs:bogus:src", "net:private:example:443", "net:*", "net:private", "model:call:a",
  "proc:spawn:npm *", "proc:spawn:npm", "proc:spawn:npmx", "proc:spawn:???", "proc:spawn:🚀",
  "messages:read", "invalid", "",
]
const actions = ["*", "fs:read", "fs:*", "net:private", "net:*", "proc:*", "proc:spawn", "model:*", "messages:*"]
const resources = ["", "**", "src/**", "src/x", "./src/**", "/src/**", "src/../x", "foo/**", "npm *", "?*", "??",
  "example:*", "example:443", "x", "🚀", ".", "src//x"]

let equal = 0
let stricter = 0
const verdictRank = (error?: string) => error === undefined ? 0 : error === "approval_required" ? 1 : 2
for (let sample = 0; sample < 512; sample++) {
  const capabilities = Array.from({ length: roll(6) }, () => pick(claims))
  const request = { name: "fixture-tool", capabilities, slot: { chain: "fixture", link: 0, ordinal: 0 } }
  const rules = Array.from({ length: roll(12) }, () => ({
    effect: pick(["allow", "ask", "deny"]),
    pattern: { action: pick(actions), resource: pick(resources) },
  }))
  const policy = Authorize.layerRules(rules.map(ruleFromWire))
  const outcome = await Effect.runPromise(Effect.gen(function*() {
    const authorizer = yield* Authorize.Authorize
    return yield* Effect.flip(authorizer.authorize(request))
      .pipe(Effect.option)
  }).pipe(Effect.provide(policy)))
  const input = { request, rules }
  const output = Bun.spawnSync({
    cmd: [binary, "permission", "authorize", "--json"], stdin: Buffer.from(JSON.stringify(input)),
    stdout: "pipe", stderr: "pipe",
  })
  const detail = `seed ${seed} sample ${sample} ${JSON.stringify(input)}`
  assert(output.exitCode === 0 || output.exitCode === 1, detail)
  const actual = output.exitCode === 0 ? undefined : JSON.parse(output.stderr.toString())
  assert(actual === undefined || actual.error === "denied" || actual.error === "approval_required", detail)
  const expected = Option.isNone(outcome) ? undefined : outcome.value
  assert(verdictRank(actual?.error) >= verdictRank(expected?.code), detail)
  if (actual?.error !== expected?.code) {
    stricter += 1
  } else {
    equal += 1
    if (expected !== undefined) {
      const prefix = `"${request.name}" ${expected.code === "denied" ? "is denied" : "needs approval"} for `
      assert(expected.message.startsWith(prefix), detail)
      if (actual.claim !== expected.message.slice(prefix.length)) {
        // An earlier denied scope can change after the native fail-closed fixes.
        assert.equal(actual.error, "denied", detail)
        assert(capabilities.includes(actual.claim), detail)
      }
    } else {
      const { policyDigest, ...receipt } = JSON.parse(output.stdout.toString())
      assert.deepEqual(receipt, { authorized: true, ...request }, detail)
      assert.match(policyDigest, /^[0-9a-f]{64}$/, detail)
    }
  }
}

console.log(`Compared 512 pinned Smithers authorization decisions with seed ${seed}. Blood matched ${equal} and tightened ${stricter}.`)
