// Run inside the pinned Smithers source using its installed dependencies.
import assert from "node:assert/strict"
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { resolve } from "node:path"

const { Option, Schema } = await import(resolve("node_modules/effect/dist/index.js"))
const { fromMarkdown } = await import(resolve("packages/smithers/agent/registry/src/MarkdownFlow.ts"))
const { FlowDescriptor, Provenance } = await import(resolve("packages/smithers/agent/registry/src/Descriptor.ts"))
const binary = resolve(process.argv[2])
const root = mkdtempSync(resolve(tmpdir(), "blood-markdown-descriptor-"))
const baseDirectory = resolve(root, "demo")
mkdirSync(baseDirectory)
const path = resolve(baseDirectory, "SKILL.md")
const encode = Schema.encodeSync(FlowDescriptor)
let seed = 81967
const pick = <T>(choices: readonly T[]): T => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return choices[Math.floor(seed * choices.length / 2 ** 32)]!
}
const valid = [
  "",
  "allowed-tools: read grep",
  "flows: [read, grep]\ncapabilities: [read, read, grep]",
  "capabilities: []\neffects: {reads: [input], writes: [], mode: expected}",
  "capabilities: 'read fs:write:a'\neffects: {tier: sealed}",
  "capabilities: [fs:read:a]\neffects: {reads: 1, onConflict: lane}",
  "model: [primary, fallback]\nplacement: remote\ndisable-model-invocation: true",
  "model: ' ' \ndisable-model-invocation: 1",
  "model: {unreadable: model}\nmetadata: {nested: []}\nlicense: []\ninput: [args]",
  "name: 'demo-other'\ncompatibility: 'abc'\nschema: denied\nextra: value",
  "name: -bad-\nbudget: {tokens: 0x100, milliseconds: 5e2, usd: .125, onExceeded: park}",
  "budget: {milliseconds: 9007199254740991, onExceeded: skip-remaining}\ndeadline: 1.125 seconds",
  "deadline: 0.9999995 millis",
  "deadline: 9007199254740991000000 nanos",
  "sandbox: {provider: container, network: {allow: ['*.Example.org', localhost]}, cpus: 0.5, memoryMib: 2048, timeoutSecs: 12}",
  "placement: sandbox\nsandbox: {provider: daytona, network: none}",
  "sandbox: {provider: cloudflare, network: open}",
  "documentation: &details {first: value}\nmetadata: *details",
]
const invalid = [
  "capabilities: {read: no}", "model: []", "model: [good, ' ']",
  "budget: {tokens: 0, usd: -2, milliseconds: 0.1, onExceeded: vague, typo: 1}",
  "budget: {onExceeded: park}", "budget: none", "deadline: 1.5", "deadline: 0",
  "deadline: 9007199254740992 millis", "deadline: 12 hrs",
  "sandbox: default", "sandbox: {provider: missing}", "sandbox: {provider: container, memoryMIB: 2}",
  "placement: local\nsandbox: {provider: container}", "placement: unknown\nsandbox: {provider: command}",
  "sandbox: {provider: container, network: {allow: ['ok.-no.org']}}",
  "sandbox: {provider: container, network: {allow: ['ok.*.org']}}",
  "sandbox: {provider: container, network: {verbose: yes}}", "sandbox: {provider: container, cpus: 0}",
  "sandbox: {provider: container, memoryMib: 1.5}", "sandbox: {provider: container, timeoutSecs: 0}",
]
let checks = 0
const compare = (text: string, naming: "path" | "frontmatter", undeclaredCapabilities: "all" | "none", name?: string) => {
  const provenance = new Provenance({ source: "fixture", root })
  writeFileSync(path, text)
  const reference = fromMarkdown({ text, path, baseDirectory, naming, dirBasename: "demo",
    name: Option.fromUndefinedOr(name), provenance, undeclaredCapabilities })
  const result = Bun.spawnSync([binary, "registry", "describe-markdown"], {
    stdin: Buffer.from(JSON.stringify({ path, naming, name, provenance, undeclaredCapabilities })),
  })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.deepEqual(JSON.parse(result.stdout.toString()), {
    warnings: reference.warnings,
    descriptor: Option.isSome(reference.descriptor) ? JSON.parse(JSON.stringify(encode(reference.descriptor.value))) : null,
  }, JSON.stringify({ naming, undeclaredCapabilities, text }))
  checks++
}

try {
  for (const fields of [...valid, ...invalid]) {
    for (const naming of ["path", "frontmatter"] as const) {
      for (const permit of ["all", "none"] as const) {
        compare(`---\ndescription: Fixture\n${fields}\n---\nBody\n`, naming, permit)
      }
    }
  }
  for (let index = 0; index < 240; index++) {
    const details = pick(["description: Fixture", "description: ''", "description: [invalid]", `description: ${"雪".repeat(1025)}`])
    const fields = pick([...valid, ...invalid])
    const ending = pick(["\n", "\r\n"])
    const lines = ["---", details, ...fields.split("\n"), "---", "Body", ""]
    compare(pick(["", "\uFEFF"]) + lines.join(ending), pick(["frontmatter", "path"]), pick(["all", "none"]), pick([undefined, "scope/demo"]))
  }
  compare("body only", "path", "none")
  compare("---\n---\n", "path", "none")
  console.log(`Compared ${checks} encoded Markdown descriptors and warning lists with the pinned Smithers registry.`)
} finally {
  rmSync(root, { recursive: true, force: true })
}
