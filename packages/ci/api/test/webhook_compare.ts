// Reference-only. All fixture keys are public strings from Surfaces.test.ts.
// No live transport or destination participates in the comparison.
import { strict as assert } from "node:assert"
import { createHash, createHmac } from "node:crypto"
import { resolve } from "node:path"

const root = process.argv[2]
if (!root) throw Error("Expected <reference packages/ci>")
const hooks = await import(resolve(root, "src/api/Webhooks.ts"))
const native = await Bun.file(new URL("../src/webhook_oracle_tests.blood", import.meta.url)).text()

const hashes: string[] = []
function check(name: string, rows: unknown[]) {
  const body = rows.map(row => JSON.stringify(row) + "\n").join("")
  const hash = createHash("sha256").update(body).digest("hex")
  hashes.push(hash)
  console.log(name, rows.length, hash)
}

const key = "whsec_test"
const macs = []
for (const k of [key, "k".repeat(64), "k".repeat(200), "clé-秘密", ""]) {
  for (const text of ["", "hello", "x".repeat(1000), "naïve ☃"]) {
    const expected = createHmac("sha256", k).update(text).digest("hex")
    assert.equal(hooks.hmacSha256(k, text), expected)
    macs.push(expected)
  }
}
check("macs", macs)

const at = 1767100000
const header = hooks.sign(key, at, "dlv_1", "{}")
const sample = { header, timestamp: String(at), deliveryId: "dlv_1", rawBody: "{}" }
const verifications = []
for (const delta of [-301, -300, -1, 0, 1, 300, 301]) {
  verifications.push(hooks.verify(key, sample, at + delta))
}
for (const timestamp of [null, "", "soon", "0001767100000", "001767100000", "1767100000 ", "+1767100000", "0"]) {
  verifications.push(hooks.verify(key, { ...sample, timestamp }, at))
}
for (const candidate of [
  null, "", "v0=abc", "v1=", header + "00", header.toUpperCase(), "v1=" + header.slice(3).toUpperCase(),
  "v1=" + "0".repeat(64) + ", " + header, "\uFEFF" + header + "\u2003, v2=unknown",
  "v1=old, " + header + ",v1=x", " \t" + header + " \n", header + "\u0085",
]) {
  verifications.push(hooks.verify(key, { ...sample, header: candidate }, at))
}
for (const deliveryId of [null, "", "dlv_2"]) verifications.push(hooks.verify(key, { ...sample, deliveryId }, at))
for (const rawBody of ["{ }", "{}\n", "🩸"]) verifications.push(hooks.verify(key, { ...sample, rawBody }, at))
verifications.push(hooks.verify("other", sample, at))
check("verification", verifications)

const event = { v: 1, id: "ev_1", repo: "orchard", line: "press", rev: 0, epoch: 2, seq: 1,
  at: "2026-12-30T14:02:41.000Z", type: "operation.changed",
  data: { id: "op_1", key: "s", rev: 0, seq: 1, oid: null, state: "accepted", issue: null, proof: null, repair: null } }
const request = hooks.delivery(key, event, "dlv_9", at)
check("delivery", [request])
const decisions = []
for (let attempt = 0; attempt <= 7; attempt++) {
  decisions.push(hooks.afterAttempt(attempt, null))
  for (let status = 0; status <= 601; status++) decisions.push(hooks.afterAttempt(attempt, status))
}
check("decisions", decisions)
for (const hash of hashes) assert.ok(native.includes(hash), "unmatched Blood oracle " + hash)
