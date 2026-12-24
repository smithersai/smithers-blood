// Run inside the pinned Smithers source with its Bun VibeLang loader.
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"

const { loadBody, renderPrompt } = await import(resolve("packages/smithers/agent/registry/src/MarkdownFlow.ts"))
const { digest } = await import(resolve("packages/smithers/flows/core/src/Digest.ts"))
const binary = resolve(process.argv[2])
const base = realpathSync(mkdtempSync(join(tmpdir(), "blood-markdown-oracle-")))
const path = join(base, "flow.mdx")

function run(args: string[], input?: unknown) {
  const result = Bun.spawnSync([binary, "registry", ...args], { stdin: input === undefined ? undefined : Buffer.from(JSON.stringify(input)) })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.equal(result.stderr.toString(), "")
  return JSON.parse(result.stdout.toString())
}

let seed = 81803
const choose = <T>(values: readonly T[]): T => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return values[Math.floor(seed * values.length / 2 ** 32)]!
}

try {
  const terminators = ["", "\n", "\r\n", "\u2028", "\u2029", "\r"]
  for (let index = 0; index < 96; index++) {
    const begin = choose(["", "---\n", "\ufeff---\r\n", "--- \n", "\ufeff"])
    const field = choose(["description: Snow 雪\n", " \t---\n", "description: |\r\n next\r\n", ""])
    const close = choose(["---", "---  \t", "   ---", "---x", ""])
    const trailing = choose(["# Body", "\n## Body\r\n---\n", "", "😀\t"])
    const raw = Buffer.from(begin + field + close + choose(terminators) + trailing)
    writeFileSync(path, raw)
    const body = run(["measure-markdown", path])
    assert.deepEqual(body, { _tag: "Markdown", path, baseDirectory: base, contentDigest: digest(raw) })
    const expected = loadBody(new TextDecoder().decode(raw), base)
    assert.deepEqual(run(["load-markdown"], body), JSON.parse(JSON.stringify(expected)))
    const args = choose(["", " ", "Snow 雪\r\n", "line\n2"])
    assert.equal(run(["run-prompt"], { body, args }), renderPrompt(expected, { args }))
  }
  console.log("Compared 96 verified Markdown bodies and prompts with the pinned Smithers registry.")
} finally {
  rmSync(base, { recursive: true, force: true })
}
