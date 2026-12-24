// Run from the pinned Smithers source with bun --preload vibelang/bun.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { mkdtempSync, readFileSync, readdirSync, realpathSync, rmSync, writeFileSync } from "node:fs"
import { createRequire } from "node:module"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"

const flows = resolve("packages/smithers/flows")
const require = createRequire(join(flows, "artifacts/package.json"))
const url = (id: string) => pathToFileURL(require.resolve(id)).href
const Effect: typeof import("effect/Effect") = await import(url("effect/Effect"))
const Fs = await import(url("effect/FileSystem"))
const Path = await import(url("effect/Path"))
const NodeFs = await import(url("@effect/platform-node/NodeFileSystem"))
const NodePath = await import(url("@effect/platform-node/NodePath"))
const NodeCrypto = await import(url("@effect/platform-node/NodeCrypto"))
const { makeFileSystem } = await import(join(flows, "artifacts/src/ArtifactStore.ts"))
const { withLease } = await import(join(flows, "artifacts/src/FileLease.ts"))

const binary = resolve(process.argv[2])
const scratch = mkdtempSync(join(realpathSync(tmpdir()), "blood-artifacts-upstream-"))
const directory = join(scratch, ".flows", "objects")
const lockDir = join(directory, ".locks")
const seed = 80431
let state = seed
const rand = () => {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return state >>> 16
}

function native(verb: string, args: string[], stdin?: Uint8Array, error?: string) {
  const result = Bun.spawnSync([binary, "artifacts", verb, "--workspace", scratch, ...args], {stdin})
  if (error !== undefined) {
    assert.equal(result.exitCode, 1)
    assert.equal(result.stderr.toString(), error + "\n")
    assert.equal(result.stdout.length, 0)
  } else {
    assert.equal(result.exitCode, 0, result.stderr.toString())
    assert.equal(result.stderr.length, 0)
  }
  return result.stdout
}

try {
  await Effect.runPromise(Effect.gen(function*() {
    const fs = yield* Fs.FileSystem
    const path = yield* Path.Path
    const store = makeFileSystem(fs, path, {directory})
    const observed: string[] = []
    for (let index = 0; index < 24; index++) {
      const data = Uint8Array.from({length: index === 0 ? 0 : rand() % 2048}, () => rand() & 0xff)
      const digest = createHash("sha256").update(data).digest("hex")
      if (index % 2 === 0) {
        assert.equal(yield* store.put(data), digest)
        assert.deepEqual(native("get", [digest]), Buffer.from(data))
      } else {
        assert.equal(JSON.parse(native("put", [], data).toString()), digest)
        assert.deepEqual(Buffer.from(yield* store.get(digest)), Buffer.from(data))
      }
      observed.push(digest)
    }
    const missing = createHash("sha256").update("absent-from-both").digest("hex")
    const list = [...observed.slice(0, 4), missing, observed[8], missing]
    assert.deepEqual(JSON.parse(native("find-missing", [], Buffer.from(JSON.stringify(list))).toString()),
      yield* store.findMissing(list))

    const payload = Uint8Array.of(0, 239, 255, 47)
    const digest = yield* store.put(payload)
    const leaf = join(directory, digest.slice(0, 2), digest)
    const lock = join(lockDir, digest + ".lock")
    yield* withLease(fs, lock, Effect.sync(() => {
      const owner = readFileSync(lock, "utf8")
      native("put", [], payload, "unavailable")
      assert.equal(readFileSync(lock, "utf8"), owner)
      assert.deepEqual(readFileSync(leaf), Buffer.from(payload))
    }), cause => cause)
    assert.deepEqual(readdirSync(lockDir), [])

    writeFileSync(leaf, "corrupted")
    native("get", [digest], undefined, "artifact_corruption")
    const corrupt = yield* Effect.flip(store.get(digest))
    assert.equal(corrupt.code, "artifact_corruption")
    assert.equal(JSON.parse(native("put", [], payload).toString()), digest)
    assert.deepEqual(Buffer.from(yield* store.get(digest)), Buffer.from(payload))
  }).pipe(Effect.provide(NodeFs.layer), Effect.provide(NodePath.layer), Effect.provide(NodeCrypto.layer)))
  console.log(`Exchanged 24 binary artifacts with the pinned Smithers store and preserved an active JS lease, seed ${seed}.`)
} finally {
  rmSync(scratch, {recursive: true, force: true})
}
