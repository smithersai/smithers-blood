// Run from Smithers 22e35152 with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "plan/package.json"))
const Effect: typeof import("effect/Effect") = await import(pathToFileURL(require.resolve("effect/Effect")).href)
const StepKey = await import(join(flows, "plan/src/StepKey.ts"))
const Migrations = await import(join(flows, "engine-store/src/Migrations.ts"))
const BunDatabase = await import(join(flows, "database/src/bun/BunDatabase.ts"))
const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-reference-upstream-"))
const seed = 79537
let state = seed
const sample = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 14
}
const paths = [
  [], ["files"], ["files", "0"], ["files", "2", "id"], ["files", "3"], ["files", "0", "length"],
  ["files", "length"], ["files", "length", "length"], ["files", "01"], ["files", "-0"], ["files", "1e0"],
  ["constructor"], ["hasOwnProperty"], ["toString"], ["__proto__", "field"], ["雪", "0"], ["01"], ["null"],
]

try {
  const database = join(scratch, "state.sqlite")
  await Effect.runPromise(Migrations.run.pipe(Effect.provide(BunDatabase.layer({ filename: database, settings: {} }))))
  for (let index = 0; index < 72; index++) {
    const object = JSON.parse('{"__proto__":{"field":"own"},"01":true,"null":null}')
    object.files = ["path", null, { id: sample() }]
    object["雪"] = [sample(), "🚀"]
    const path = paths[index % paths.length]
    const reference = StepKey.project(object, path)
    const command = Bun.spawnSync([binary, "workflow-example", database, scratch], {
      stdin: Buffer.from(JSON.stringify({
        runId: `projection-${index}`, hostId: "reference-interop",
        definition: { name: "ReferenceInterop", concurrency: { steps: 4 }, steps: [
          { node: { id: "source", kind: "step", priority: 0, dependsOn: [] },
            action: "echo-input", input: object },
          { node: { id: "consumer", kind: "step", priority: 0, dependsOn: ["source"] },
            action: "echo-input", inputFrom: { from: "source", path } },
        ] },
      })),
    })
    if (reference === undefined) {
      assert.equal(command.exitCode, 1)
      assert.equal(command.stdout.toString(), "")
      assert.equal(command.stderr.toString(), "unresolved_reference\n")
    } else {
      assert.equal(command.exitCode, 0, command.stderr.toString())
      const result = JSON.parse(command.stdout.toString())
      assert.equal(result.status, "completed")
      assert.deepEqual(result.outputs[1].value, reference)
    }
  }
  console.log(`Matched 72 own-property reference projections with the pinned Smithers JS implementation using seed ${seed}.`)
} finally {
  rmSync(scratch, { recursive: true })
}
