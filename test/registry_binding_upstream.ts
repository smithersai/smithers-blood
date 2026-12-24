// Run in the pinned Smithers checkout with its Effect platform dependencies.
import assert from "node:assert/strict"
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { resolve } from "node:path"

const binary = resolve(process.argv[2])
const { Effect, Layer, Option, Result, Schema } = await import(resolve("node_modules/effect/dist/index.js"))
const fs = await import(resolve("node_modules/@effect/platform-node/dist/NodeFileSystem.js"))
const paths = await import(resolve("node_modules/@effect/platform-node/dist/NodePath.js"))
const layer = Layer.merge(fs.layer, paths.layer)
const { fromMarkdown } = await import(resolve("packages/smithers/agent/registry/src/MarkdownFlow.ts"))
const { Provenance, declarationDigest, executionDigest } = await import(resolve("packages/smithers/agent/registry/src/Descriptor.ts"))
const { ExecutableError, fromDescriptor } = await import(resolve("packages/smithers/agent/registry/src/Executable.ts"))
const encodeError = Schema.encodeSync(ExecutableError)
const root = mkdtempSync(resolve(tmpdir(), "blood-markdown-binding-"))
const baseDirectory = resolve(root, "skill")
mkdirSync(baseDirectory)
const path = resolve(baseDirectory, "SKILL.md")
const names = ["agent", "capture", "reader"]
const delegates = names.map(_tag => ({
  _tag,
  call: () => { throw new Error("Binding must not run the delegate") },
  execute: () => Effect.die("Binding must not run the delegate"),
}))

const native = (operation: string, input: unknown) => {
  const call = Bun.spawnSync([binary, "registry", operation], { stdin: Buffer.from(JSON.stringify(input)) })
  return { code: call.exitCode, result: JSON.parse((call.exitCode === 0 ? call.stdout : call.stderr).toString()) }
}
let seed = 82013
const pick = <T>(items: readonly T[]): T => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return items[Math.floor(seed * items.length / 2 ** 32)]!
}
let matches = 0
try {
  for (let index = 0; index < 160; index++) {
    const flows = pick(["", "flows: [reader]", "flows: [missing]", "flows: [reader, capture]", "flows: ['雪', reader]"])
    const model = pick(["", "model: round", "model: [seat, backup]"])
    const sandbox = pick(["", "placement: remote", "placement: client",
      "sandbox: {provider: container, network: none, memoryMib: 2000, cpus: 1.5}"])
    const limits = pick(["", "deadline: 1 hour", "budget: {usd: 0.001, tokens: 100, onExceeded: park}"])
    const capabilities = pick(["", "capabilities: [read, '𐐷', '', read]", "capabilities: []", "capabilities: [fs:write:out]"])
    const content = ["---", "description: measured skill", flows, model, sandbox, limits, capabilities,
      "---", `Body number ${index}`].join("\n")
    const pack = pick([undefined, { name: "bundle", version: "1", origin: "local" as const }])
    const undeclaredCapabilities = pack ? "none" as const : pick(["all", "none"] as const)
    const provenance = new Provenance({ root, source: "project", ...(pack ? { pack } : {}) })
    const entry = { path, provenance, undeclaredCapabilities }
    writeFileSync(path, content)
    const reference = fromMarkdown({ ...entry, baseDirectory, dirBasename: "skill", name: Option.none(), naming: "path", text: content })
    const descriptor = Option.getOrThrow(reference.descriptor)
    const approvedExecutionDigest = executionDigest(descriptor)!
    const expected = { executionDigest: approvedExecutionDigest, declarationDigest: declarationDigest(descriptor) }
    assert.deepEqual(native("identify-markdown", entry), { code: 0, result: { identity: expected, warnings: reference.warnings } })
    const input = { args: pick(["", "inspect", "雪"]) }
    const agent = pick(["agent", "capture"])
    const actual = native("bind-markdown", { entry, approvedExecutionDigest, ...input, availableDelegates: names, agent })
    const resolved = await Effect.runPromise(Effect.result(Effect.provide(fromDescriptor(descriptor, { delegates, agent }), layer)))
    if (Result.isFailure(resolved)) {
      assert.equal(actual.code, 1)
      assert.deepEqual(actual.result, JSON.parse(JSON.stringify(encodeError(resolved.failure))))
    } else {
      assert.equal(actual.code, 0)
      const executable = resolved.success
      assert.deepEqual(actual.result, {
        identity: expected, delegate: executable.delegate, invocation: executable.invocation(input),
        effects: descriptor.effects, warnings: reference.warnings,
        ...(descriptor.sandbox === undefined ? {} : { sandbox: descriptor.sandbox }),
        ...(descriptor.budget === undefined ? {} : { budget: descriptor.budget }),
      })
    }
    matches++
  }
  console.log(`Compared ${matches} identity and binding cases with Smithers JS execution and declaration digests and its real descriptor bridge.`)
} finally {
  rmSync(root, { recursive: true, force: true })
}
