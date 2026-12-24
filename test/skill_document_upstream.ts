// Run inside the pinned Smithers source with the project dependencies installed.
import assert from "node:assert/strict"
import { resolve } from "node:path"

const { parseSkill } = await import(resolve("packages/smithers/flows/core/src/Markdown.ts"))
const binary = resolve(process.argv[2])
const input = (name: string, description: string, extra: string) =>
  `---\nname: ${name}\ndescription: ${description}\n${extra}\n---\n\n# Body 雪\r\n`

let seed = 81877
const choose = <T>(values: readonly T[]): T => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return values[Math.floor(seed * values.length / 2 ** 32)]!
}

let accepted = 0
let refused = 0
for (let index = 0; index < 132; index++) {
  const valid = index % 3 !== 0
  const name = valid ? `sample-${index}` : choose(["[wrong]", "a--b", "ABC", "", "foo-", "金", "x".repeat(65)])
  const desc = valid ? choose(["snow", "false", "' text 🐈 '", ">-\n  one\n  two", "😀".repeat(600)])
    : choose(["", "[]", "valid", "🐈".repeat(1025)])
  const metadata = choose(["allowed-tools: 'tool-a\u{feff}tool-b'", "metadata: { count: 42, enabled: true }",
    "license: ~", "flags: &same [false, 42]\nalias: *same", "compatibility: ' '", "metadata: {empty: }"])
  const text = input(name, desc, metadata)
  const expected = parseSkill(text)
  const actual = Bun.spawnSync([binary, "registry", "parse-skill"], { stdin: Buffer.from(text) })
  if (expected._tag === "Success") {
    assert.equal(actual.exitCode, 0, actual.stderr.toString())
    assert.equal(actual.stderr.toString(), "")
    assert.deepEqual(JSON.parse(actual.stdout.toString()), JSON.parse(JSON.stringify(expected.success)))
    accepted++
  } else {
    assert.equal(actual.exitCode, 1, actual.stdout.toString())
    assert.equal(actual.stdout.toString(), "")
    assert.equal(JSON.parse(actual.stderr.toString()).code, expected.failure.code)
    refused++
  }
}
console.log(`Compared ${accepted} accepted and ${refused} refused skills with pinned Smithers.`)
