// Run from the pinned Smithers checkout with its dependencies installed.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve(process.cwd(), "packages/smithers/flows")
const require = createRequire(join(flows, "keys/package.json"))
const Effect = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const Digest = await import(pathToFileURL(require.resolve("effect/crypto/Digest")).href)
const { canonicalize } = await import(join(flows, "canonical/src/Serializer.ts"))
const { deriveKey } = await import(join(flows, "keys/src/deriveKey.ts"))
const { allocationScope, invocationKey } = await import(join(flows, "flow/src/Action/StepIdentity.ts"))
const binary = resolve(process.argv[2])

const request = (verb: string, value: unknown) => {
  const reply = Bun.spawnSync([binary, "keys", verb], { stdin: Buffer.from(JSON.stringify(value)) })
  assert.equal(reply.exitCode, 0, reply.stderr.toString())
  return JSON.parse(reply.stdout.toString())
}

const run = (program: any) => Effect.runPromise(Effect.provide(program, Digest.layerWebCrypto))
let state = 70477n
const next = () => {
  state = BigInt.asUintN(64, state * 6364136223846793005n + 1442695040888963407n)
  return state
}
const view = new DataView(new ArrayBuffer(8))
const numbers = [Number.MIN_VALUE, Number.MAX_VALUE, 333333333.33333329, -0, 0, 1e20, 1e21, 1e-6, 1e-7]
for (let i = 0; i < 2048; i++) {
  view.setBigUint64(0, next())
  const number = view.getFloat64(0)
  if (Number.isFinite(number)) numbers.push(number)
}
const value = { "10": "a", "2": "b", "𐀀": numbers, "ﬀ": { "\x00": "\n雪/🚀" } }
assert.deepEqual(request("canonical", value), { canonical: canonicalize(value) })
assert.deepEqual(request("derive", value), { key: await run(deriveKey(value)) })

for (const [index, idempotency] of [undefined, "input-🚀", { "𐀀": 123, "ﬀ": [9, "雪"] }].entries()) {
  const allocation = { kind: index % 2 ? "internal" : "action", name: "work/0:🚀", site: "/g:雪", idempotency }
  const scope = await run(allocationScope(allocation))
  assert.deepEqual(request("scope", allocation), { scope })
  const invocation = { tier: "unsealed", runId: "run-雪", ordinal: index, ...(index > 0 ? { parentScope: scope } : {}) }
  assert.deepEqual(request("invocation", invocation), { key: await run(invocationKey(invocation)) })
}

console.log(`Pinned Smithers canonical JSON, SHA-256 keys, and step identities matched for ${numbers.length} numbers.`)
