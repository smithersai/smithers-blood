// Compare the Blood fixture against ab9230be5's own @smthrs/flow sources.
// Pass the directory containing that package's src and installed dependencies.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const root = resolve(process.argv[2])
const source = (file: string) => resolve(root, "src", file)
const digest = (data: Buffer | string) => createHash("sha256").update(data).digest("hex")
for (const [file, expected] of Object.entries({
  "RetryPolicy.ts": "511349f52a41edb5de7911b0a68141110619c14c9f74d761cfa5ee8ca34065e6",
  "Action/make.ts": "44c977306550866f43588d8c98018aa974f48ef8c55d47b4b5e05aa9625c180f",
  "Action/retry.ts": "0be7878e53e118f50a289356c8403139dfe9758a2955fc0e4e881e9e56dd3c6e",
  "Action/Context.ts": "ba3d7e8a29952e8c02b8ea8c4b3b211dcdb6adf8c19278a118a84bbd8facf892",
})) assert.equal(digest(readFileSync(source(file))), expected, file)

const Policy = await import(source("RetryPolicy.ts"))
const Action = await import(source("Action/make.ts"))
const { retry } = await import(source("Action/retry.ts"))
const { CurrentAttempt } = await import(source("Action/Context.ts"))
const { Effect, Option, Schema } = await import(Bun.resolveSync("effect", root))
const base = { initialMs: 10, factor: 2, maxMs: 30, maxAttempts: 3 }
const retryable = [{ tag: "Busy", code: "429" }, { tag: "雨" }]
const policies = [
  Policy.defaultRetryPolicy, Policy.transient,
  Policy.make({ ...base, expirationMs: 32, jitterRatio: 1 }),
  Policy.make({ ...base, retryable, nonRetryable: ["雨"], jitterRatio: 0.5 }),
  Policy.make({ ...base, retryable: [] }),
  Policy.make({ ...base, retryable, factor: 0.5, expirationMs: 60 }),
]
const errors = [
  null, "offline", { name: "雨" }, { _tag: "Busy", code: "429", retryAfterMillis: 13 },
  { _tag: "Busy", code: 429 }, { _tag: "Busy", code: "503", name: "雨" },
  { name: "Busy", code: "429", retryAfterMillis: 1e7 }, { _tag: "雨", retryAfterMillis: -4 },
  { _tag: "@smthrs/engine-store/CacheCorruptionDetected" },
  { _tag: "@smthrs/engine-store/AttemptEvidenceQuarantined" },
]
const rows: string[] = []
for (const retryPolicy of policies) {
  const action = Action.make("fetch", {
    implementationVersion: "v1", payload: { source: Schema.String },
    success: Schema.String, error: Schema.Unknown, retryPolicy,
  })
  assert.equal(action.retryPolicy, retryPolicy)
  for (const attempt of [0, 1, 2, 3, 4, 7]) {
    for (const elapsedMs of [0, 22, 23, 33]) {
      for (const random of [undefined, 0, 0.5, 1]) {
        const raw = Policy.nextDelay(action.retryPolicy, attempt, { elapsedMs, random })
        const next = Option.isNone(raw) ? "-" : String(16 * raw.value)
        for (const error of errors) {
          const d = Policy.decide(action.retryPolicy, { attempt, elapsedMs, random, error })
          rows.push(next + "/" + (d._tag === "RetryAfter" ? String(16 * d.delayMs) : d.reason))
        }
      }
    }
  }
}

for (const invalid of [
  { initialMs: 0 }, { factor: -1 }, { maxMs: 1 }, { maxAttempts: 0 }, { maxAttempts: 2 ** 53 },
  { expirationMs: 0 }, { jitterRatio: 1.001 }, { retryable: [{ tag: "" }] },
  { retryable: [{ tag: "a", code: "" }] },
]) assert.throws(() => Policy.make({ ...base, ...invalid }), RangeError)

const attempts: number[] = []
const effect = Effect.gen(function* () {
  const attempt = yield* CurrentAttempt
  attempts.push(attempt)
  if (attempt < 3) return yield* Effect.fail({ _tag: "Busy" })
  return "loaded"
})
assert.equal(await Effect.runPromise(retry(effect, { times: 2 })), "loaded")
assert.deepEqual(attempts, [1, 2, 3])

const hash = digest(rows.join("\n"))
console.log(rows.length, "policy decisions, 9 refusals, attempts", attempts, hash)
const test = readFileSync(new URL("../src/retry_reference_tests.blood", import.meta.url), "utf8")
assert(test.includes(hash), "the Blood fixture must assert the pinned reference digest")
