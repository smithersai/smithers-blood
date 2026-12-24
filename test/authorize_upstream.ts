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

for (let sample = 0; sample < 512; sample++) {
  const capabilities = Array.from({ length: roll(6) }, () => pick(claims))
  const request = { name: "fixture-tool", capabilities }
  const rules = Array.from({ length: roll(12) }, () => ({
    effect: pick(["allow", "ask", "deny"]),
    pattern: { action: pick(actions), resource: pick(resources) },
  }))
  const policy = Authorize.layerRules(rules.map(ruleFromWire))
  const outcome = await Effect.runPromise(Effect.gen(function*() {
    const authorizer = yield* Authorize.Authorize
    return yield* Effect.flip(authorizer.authorize({ ...request, slot: { chain: "fixture", link: 0, ordinal: 0 } }))
      .pipe(Effect.option)
  }).pipe(Effect.provide(policy)))
  const input = { request, rules }
  const output = Bun.spawnSync({
    cmd: [binary, "permission", "authorize", "--json"], stdin: Buffer.from(JSON.stringify(input)),
    stdout: "pipe", stderr: "pipe",
  })
  const detail = `seed ${seed} sample ${sample} ${JSON.stringify(input)}`
  if (Option.isNone(outcome)) {
    assert.equal(output.exitCode, 0, detail)
    assert.deepEqual(JSON.parse(output.stdout.toString()), { authorized: true }, detail)
  } else {
    const { code, message } = outcome.value
    const prefix = `"${request.name}" ${code === "denied" ? "is denied" : "needs approval"} for `
    assert(message.startsWith(prefix), message)
    assert.equal(output.exitCode, 1, detail)
    assert.deepEqual(JSON.parse(output.stderr.toString()), { error: code, claim: message.slice(prefix.length) }, detail)
  }
}

console.log(`Matched 512 pinned Smithers agent authorization decisions with seed ${seed}.`)
