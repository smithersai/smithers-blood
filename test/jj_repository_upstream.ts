// Run inside the pinned Smithers source with its Bun VibeLang loader.
import assert from "node:assert/strict"
import { mkdtempSync, mkdirSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"

const { Effect } = await import(createRequire(resolve("package.json")).resolve("effect"))
const { Jj } = await import(resolve("packages/smithers/flows/jj/src/Jj.ts"))
const { layerAt, minimumVersion } = await import(resolve("packages/smithers/flows/jj/src/node/NodeJj.ts"))
assert.equal(minimumVersion, "0.39.0")
const binary = resolve(process.argv[2])
const executable = realpathSync(process.argv[3])
const temporary = realpathSync(mkdtempSync(join(tmpdir(), "blood-jj-oracle-")))

try {
  const config = join(temporary, "config")
  const repo = join(temporary, "repository ")
  mkdirSync(config)
  mkdirSync(repo)
  Object.assign(process.env, { HOME: config, XDG_CONFIG_HOME: config, JJ_CONFIG: "/dev/null", SMITHERS_JJ_PATH: executable })
  for (const args of [["git", "init", "--no-colocate"], ["describe", "-m", "fixture"]]) {
    if (args[0] === "describe") writeFileSync(join(repo, "tracked.txt"), "initial file\n")
    const prepared = Bun.spawnSync([executable, '--config=user.name="Fixture"', '--config=user.email="fixture@example.test"',
      "--no-pager", ...args], { cwd: repo, env: { HOME: config, XDG_CONFIG_HOME: config, JJ_CONFIG: "/dev/null" } })
    assert.equal(prepared.exitCode, 0, prepared.stderr.toString())
  }
  function runNative(method: string, ...args: string[]) {
    const result = Bun.spawnSync([binary, "jj", method, "--repo", repo, "--jj", executable, ...args])
    assert.equal(result.exitCode, 0, result.stderr.toString())
    return JSON.parse(result.stdout.toString())
  }
  let previous
  for (let n = 0; n < 18; n++) {
    writeFileSync(join(repo, "tracked.txt"), `version ${n}\n`)
    // The first implementation to capture writes the working-copy operation.
    // The other implementation then observes that exact commit and operation.
    const body = Effect.gen(function*() {
      const service = yield* Jj
      const snapshot = yield* service.snapshot()
      const root = yield* service.root(repo)
      return { snapshot, root }
    }).pipe(Effect.provide(layerAt(repo)))
    const nativeFirst = n % 2 === 0 ? runNative("snapshot") : undefined
    const expected = await Effect.runPromise(body)
    const actual = nativeFirst ?? runNative("snapshot")
    assert.deepEqual(actual, expected.snapshot)
    assert.equal(runNative("root").text, expected.root)
    if (previous !== undefined) {
      assert.equal(actual.changeId, previous.changeId)
      assert.notEqual(actual.commitId, previous.commitId)
      assert.notEqual(actual.operationId, previous.operationId)
    }
    previous = actual
  }
  console.log("Compared 18 native and pinned Smithers Jujutsu snapshots across working-copy rewrites.")
} finally {
  rmSync(temporary, {recursive: true, force: true})
}
