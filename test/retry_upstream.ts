// Run from the pinned Smithers checkout with its dependencies installed.
import assert from "node:assert/strict"
import { resolve } from "node:path"

const retry = await import(resolve("packages/smithers/flows/flow/src/RetryPolicy.ts"))
const binary = resolve(process.argv[2])
let state = 70783
const pick = (count: number) => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state % count
}

for (let index = 0; index < 192; index++) {
  const initialMs = (pick(150) + 1) / 2
  const policy = {
    initialMs,
    maxMs: initialMs + pick(10000),
    factor: [0.5, 0.75, 1, 1.5, 2, 2.25][pick(6)],
    maxAttempts: index % 3 === 0 ? pick(10) + 1 : undefined,
    expirationMs: index % 4 === 0 ? undefined : pick(5000) + 1,
    jitterRatio: [0, 1, 0.5, 0.000002, 0.18][index % 5],
    retryable: index % 13 === 0 ? [{ tag: "Provider", code: "busy" }] : undefined,
    nonRetryable: index % 17 === 0 ? ["Provider"] : undefined,
  }
  const error = {
    _tag: index % 29 === 0 ? "@smthrs/engine-store/CacheCorruptionDetected" : "Provider",
    code: index % 2 === 0 ? "busy" : "terminal",
    retryAfterMillis: index % 7 === 0 ? undefined : pick(9000) / 2 - 15,
  }
  const options = { attempt: pick(17) + 1, elapsedMs: pick(6500) / 2, random: pick(1024) / 1024, error }
  const expected = retry.decide(policy, options)
  const native = Bun.spawnSync([binary, "retry", "decide"], { stdin: Buffer.from(JSON.stringify({ policy, ...options })) })
  assert.equal(native.exitCode, 0, native.stderr.toString())
  const actual = JSON.parse(native.stdout.toString())
  assert.equal(actual._tag, expected._tag, `case ${index}`)
  if (expected._tag === "GiveUp") assert.deepEqual(actual, expected, `case ${index}`)
  else {
    assert.ok(Math.abs(actual.delayMs - expected.delayMs) <= 2 * Number.EPSILON * expected.delayMs, `case ${index}`)
  }
}

console.log("Pinned Smithers retry policy matched 192 generated decisions (seed 70783).")
