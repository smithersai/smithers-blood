// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { join, resolve } from "node:path"

const harness = resolve("packages/smithers/agent/harness")
const { cellBlocks } = await import(join(harness, "src/internal/fence.ts"))
const binary = resolve(process.argv[2])
const seed = 80731
let state = seed
const sample = (n: number) => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 12) % n
}

for (let trial = 0; trial < 64; trial++) {
  const blocks: {language: string; body: string; closed: boolean; spacer: string}[] = []
  const count = 1 + sample(6)
  for (let index = 0; index < count; index++) {
    const language = sample(3) === 0 ? "text" : "blood"
    const body = sample(2) > 0 && index > 0 ? blocks[index - 1].body : `let example = "雪-${sample(499)}-🚀"`
    const closed = index + 1 < count || sample(3) !== 0
    const spacer = sample(2) === 0 ? "\n" : "\r\n"
    blocks.push({language, body, closed, spacer})
  }
  const assemble = (asPinned: boolean) => blocks.map(block => [
    `\x60\x60\x60${asPinned && block.language === "blood" ? "js" : block.language} fixture`,
    block.body,
    ...(block.closed ? ["\x60\x60\x60 \t"] : []),
  ].join(block.spacer)).join("\n")
  const expected = cellBlocks(assemble(true))
  const result = Bun.spawnSync([binary, "model", "cell"], {stdin: Buffer.from([
    JSON.stringify({type: "text-delta", id: "assistant", text: assemble(false)}),
    JSON.stringify({type: "settle", stopReason: "stop"}),
  ].join("\n"))})
  if (expected.some((block: {closed: boolean}) => !block.closed)) {
    assert.equal(result.exitCode, 1)
    assert.deepEqual(JSON.parse(result.stderr.toString()), {error: "output_truncated"})
  } else if (expected.length === 0) {
    assert.equal(result.exitCode, 1)
    assert.deepEqual(JSON.parse(result.stderr.toString()), {error: "no_cell"})
  } else {
    assert.equal(result.exitCode, 0, result.stderr.toString())
    assert.deepEqual(JSON.parse(result.stdout.toString()), {
      source: [...new Set(expected.map((block: {body: string}) => block.body))].join("\n\n"),
      blocks: expected.length,
    })
  }
}
console.log(`Matched the pinned Smithers fence boundaries in 64 Blood cell projections, seed ${seed}.`)
