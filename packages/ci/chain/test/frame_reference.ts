// No imports from the host checkout. The harness has staged only the
// reviewed pure digest functions and a generated synthetic trace.
import assert from "node:assert/strict"
import { canonicalJson } from "./Math.ts"
import { appendSpine, frameDigest, spineDigest, stateDigest } from "./ModelState.ts"

const [initial, trace] = await Bun.stdin.json()
assert.equal(trace.length, 8)
let state = JSON.parse(initial)
const signed = Bun.argv.at(-1) === "policy"
const policy = signed ? { required: true, keys: [{issuer:"host", keyId:"synthetic-public-id"}] } : undefined
assert.deepEqual(state.signing, policy)
let history = state.spine
for (const [index, record] of trace.entries()) {
  const before = frameDigest(state)
  assert.equal(record.inspect, before)
  assert.equal(record.analyze, before)
  const next = JSON.parse(record.state)
  assert.deepEqual(next.signing, policy)
  assert.equal(next.spine.length, index + 1)
  const entry = next.spine[index]
  assert.equal(record.decision, entry.decision)
  history = appendSpine(history, entry)
  assert.deepEqual(history, next.spine)
  assert.equal(record.state, canonicalJson(next))
  assert.equal(record.digest, stateDigest(next))
  assert.equal(record.spine, spineDigest(next.spine))
  assert.equal(record.spine, spineDigest(history))
  assert.equal(record.frame, frameDigest(next))
  state = { ...next, spine: history }
  assert.equal(record.frame, frameDigest(state))
}
console.log(signed ? "policy" : "legacy", "Stage 7 matched eight full folds, sixteen frame stamps, rolling and rebuilt histories, and all checkpoint bytes")
