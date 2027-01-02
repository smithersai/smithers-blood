// Offline oracle for the core Fault.of rows and the delays underlying
// @smthrs/engine's TransientRetry{,Resume}.test.ts, revision ab9230be5.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const source = (file: string) => resolve(process.argv[2], "src", file)
for (const [file, hash] of Object.entries({
  "Fault.ts": "7611d64fa82de001516d0b3b1da8106094efee65f745efafb9bd0f9385d3203b",
  "RetryPolicy.ts": "511349f52a41edb5de7911b0a68141110619c14c9f74d761cfa5ee8ca34065e6",
})) assert.equal(createHash("sha256").update(readFileSync(source(file))).digest("hex"), hash, file)

const Fault = await import(source("Fault.ts"))
const Policy = await import(source("RetryPolicy.ts"))
const infra = { _tag: "@smthrs/kernel/Unreachable" }
const wait = { _tag: "@smthrs/flow/AttemptTimedOut" }
const provider = "@smthrs/sandbox/RemoteChildProcessSpawner/ProviderError"
const cancel = "@smthrs/flow/CancelRequestFailed"
const nested = (depth: number) => Array.from({ length: depth }).reduce(
  (cause: unknown) => ({ cause }), infra as unknown)
const cases = [
  infra, { name: infra._tag }, { _tag: "@smthrs/flow/StoreUnavailable" },
  { _tag: "@smthrs/flow/InfraInterrupt" }, { _tag: "@smthrs/flow/InfraInterruptRetriesExhausted" },
  { _tag: provider, code: "timeout" }, { _tag: provider, code: "unavailable" },
  { _tag: cancel, code: "cancel_request_failed" }, { ...wait, cause: infra },
  { ...infra, cause: { _tag: "application/InvalidInput" } }, nested(15),
]
const terminal = [
  "EAI_AGAIN", null, wait, { _tag: "application/InvalidInput" }, { ...infra, cause: wait },
  { _tag: provider, code: "spawn_error" }, { _tag: provider, code: "unknown" }, { _tag: provider },
  { _tag: cancel, code: "unsafe_interrupt_unsupported" }, { ...wait, name: infra._tag }, nested(16),
]
for (const error of cases) assert.equal(Fault.of(error).class, "infra")
for (const error of terminal) assert.notEqual(Fault.of(error).class, "infra")
const delay = (attempt: number, elapsedMs: number) => {
  const d = Policy.decide(Policy.transient, { attempt, error: infra, elapsedMs })
  return d._tag === "RetryAfter" ? d.delayMs : null
}
const at = [0]
for (;;) {
  const now = at.at(-1)!
  const next = delay(at.length, now)
  if (next === null) break
  assert(next > 0 && at.length < 40)
  at.push(now + next)
}
assert.deepEqual(at.slice(0, 8), [0, 5000, 15000, 35000, 75000, 155000, 315000, 615000])
assert.equal(at.at(-1), 7200000)
assert.equal(delay(4, 0), 40000)
assert.equal(delay(7, 7195000), 5000)
assert.equal(delay(7, 7195001), null)
assert.equal(delay(7, 7199990), null)
console.log("Pinned Smithers", cases.length + terminal.length, "faults", at.join(","))
