// Run only the simulator from DifferentialFuzz.test.ts. The Python driver
// verifies the original file's digest before selecting its generator.
import { canonicalHash, canonicalJson, sha256Hex } from "../src/index.ts"
import { initialWorld, runOp, worldView, FNV_INIT, fnv } from "./harness.ts"
import { traces } from "./generated.ts"
import { readFileSync } from "node:fs"
import { strict as assert } from "node:assert"

const path = new URL("fixtures/lean-oracle-receipt.jsonl", import.meta.url)
const rows = readFileSync(path, "utf8")
  .trim()
  .split("\n")
  .map((line) => JSON.parse(line))
const trailer = rows.pop()
assert.equal(trailer.trailer, true)
assert.equal(trailer.traces, 500)
assert.equal(traces.length, rows.length)
for (const [index, trace] of traces.entries()) {
  const lean = rows[index]
  const input = JSON.parse(trace.line)
  const inputFnv = fnv(FNV_INIT, trace.line + "\n")
  const finalFnv = fnv(FNV_INIT, canonicalJson(worldView(trace.world)))
  assert.equal(lean.seed, trace.seed)
  assert.equal(lean.ops, trace.results.length)
  assert.equal(lean.inputFnv, inputFnv)
  assert.equal(lean.finalFnv, finalFnv)
  assert.equal(lean.digest, trace.digest)
  if (lean.results !== undefined) {
    assert.deepEqual(lean.results, trace.results)
    assert.equal(canonicalJson(lean.final), canonicalJson(worldView(trace.world)))
  }
  let world = initialWorld(input.replicas)
  const stateHashes = []
  for (const op of input.ops) {
    const ran = runOp(world, op)
    world = ran.world
    stateHashes.push(sha256Hex(canonicalJson(ran.touched)))
  }
  const finalHash = canonicalHash(worldView(trace.world))
  const expected = {
    seed: trace.seed,
    ops: trace.results.length,
    digest: trace.digest,
    inputFnv,
    finalFnv,
    finalHash,
    results: trace.results,
    stateHashes,
  }
  console.log(JSON.stringify([trace.line, expected]))
}
