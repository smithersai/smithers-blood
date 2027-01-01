// Functional interoperability only, with the public synthetic fixture from
// the Stage 7 draft. No policy or key material crosses the process boundary.
import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { canonicalDigest as d } from "./Math.ts"
import { isStrict } from "./ModelCore.ts"
import { Proof as ProofSchema, type Proof, type Result, type SigningKey } from "./ModelProof.ts"
import { complete, coverageOf, denials, proofId, recordOf, sign, verify } from "./Proof.ts"

const [subject, obligation] = await Bun.file("fixture.json").json()
const units = obligation.units.map((id: string) => ({
  id, inputs: d(["inputs", id, ""]), outputs: d(["outputs", id])
}))
const rows: Result[] = units.map(({ id, inputs, outputs }) => ({
  unit: id, inputs, key: d(["key", id, inputs]), outputs: d(["produced", id, outputs]),
  status: "passed_fresh", attempt: "a1", tries: ["pass"], exit: 0,
  witness: d(["witness", id]), sourceProof: null, failure: null
}))
const current = {
  subject, obligations: [obligation], units,
  issuers: [{ id: "host", capabilities: ["measure", "proof"] }],
  openTraps: [], revoked: [], taint: [], admissible: []
} as const
const base = {
  subject, required: [obligation.id], rows, receipt: { digest: d(["receipt", "c1"]), ok: true, units: 12 },
  coverage: coverageOf(rows), recorder: d("recorder"), fresh: true, processExit: 0, issuer: "host", issuedSeq: 2
}
const plain = { ...base, id: proofId(base) }
assert.equal(plain.id, "07f9ef923c6b52f7b973b8e4216af9020a9c04a0762a22f125445353429f5e13")
const key: SigningKey = { issuer: "host", keyId: "line-key-1", secret: "a".repeat(64) }
const next: SigningKey = { issuer: "host", keyId: "other-key", secret: "b".repeat(64) }
const policies = [
  { required: true, keys: [key] }, { required: false, keys: [next, key] },
  // Blood's default is the explicit optional empty policy, never undefined.
  { required: false, keys: [] }
]
const signed = sign(base, key)
assert.equal(signed.id, "fa1ec29f159a80636f1140dc768e43a7054b6c646441bd42cae8a7bd230bfebb")
assert.equal(signed.signature, "ae9e3b09aa191e21e41a36979c1c7af9413f7ff582e0eb54f068a279c11eb104")
const cases = [base]
for (let i = 0; i < rows.length; i++) {
  const rotated = [...rows.slice(i), ...rows.slice(0, i)]
  const changed: Result[] = rotated.map((row, j) => {
    if (j !== 0) return row
    if (i % 3 === 0) return { ...row, status: "failed", tries: ["fail"], failure: "red", exit: 1 }
    if (i % 3 === 1) return { ...row, status: "reused", sourceProof: signed.id }
    return { ...row, attempt: `新-😀-\n${i}`, tries: ["pass"] }
  })
  cases.push({ ...base, issuedSeq: i + 3, rows: changed, coverage: coverageOf(changed),
    fresh: i % 3 !== 1, recorder: d(["recorder", i]), processExit: i % 3 === 0 ? 1 : 0 })
}
const unsigned = cases.map(body => ({ ...body, id: proofId(body) }))
const candidates: Proof[] = []
for (const body of cases) {
  const first = sign(body, key)
  const second = sign(body, next)
  const { issuerKeyId: _name, ...keyless } = first
  const { signature: _signature, ...tagless } = first
  const delayed = { ...first, issuedSeq: body.issuedSeq + 10 }
  candidates.push({ ...body, id: proofId(body) }, first, second, tagless, { ...keyless, id: proofId(keyless) },
    { ...delayed, id: proofId(delayed) }, { ...first, id: second.id })
}
for (const p of candidates) assert.ok(isStrict(ProofSchema, p))
const shapes = [
  signed, plain, { ...plain, issuerKeyId: key.keyId }, { ...plain, signature: signed.signature },
  { ...plain, issuerKeyId: null }, { ...signed, signature: null }, { ...signed, issuerKeyId: "" },
  { ...signed, signature: "not-hex" }, { ...plain, trusted: true }, { ...signed, signature: 3 }
]
const encode = (proof: unknown) => JSON.stringify(proof)
const body = JSON.stringify({
  current, unsigned: unsigned.map(encode), candidates: candidates.map(encode), shapes: shapes.map(encode)
})
const execution = spawnSync(process.argv[2]!, [], { input: body, encoding: "utf8", maxBuffer: 8 * 1024 * 1024 })
assert.equal(execution.status, 0, execution.stderr)
const result = JSON.parse(execution.stdout)
assert.deepEqual(result.decodes, shapes.map(p => isStrict(ProofSchema, p)))
assert.equal(result.signed.length, cases.length)
for (const [index, p] of result.signed.entries()) {
  assert.ok(isStrict(ProofSchema, p))
  assert.deepEqual(p, sign(cases[index]!, key))
  assert.equal(verify(p, policies[0]), null)
}
assert.equal(result.verdicts.length, candidates.length)
for (const [index, p] of candidates.entries()) {
  const checks = policies.map(signing => {
    const authority = { ...current, signing }
    return { reason: verify(p, signing), denials: denials(p, authority), complete: complete(p, authority) }
  })
  assert.deepEqual(result.verdicts[index], { id: proofId(p), record: recordOf(p), checks }, `candidate ${index}`)
}
console.log(`Stage 7 matched ${cases.length} issued proofs, ${candidates.length} records, ` +
  `${candidates.length * policies.length} policy assessments and ${shapes.length} schema cases`)
