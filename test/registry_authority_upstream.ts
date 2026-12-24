// Run inside the pinned Smithers source with its project dependencies installed.
import assert from "node:assert/strict"
import { resolve } from "node:path"

const { projectEffects } = await import(resolve("packages/smithers/agent/registry/src/internal/Authority.ts"))
const binary = resolve(process.argv[2])
let seed = 81929
const pick = <T>(choices: readonly T[]): T => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return choices[Math.floor(seed * choices.length / 2 ** 32)]!
}

for (let index = 0; index < 240; index++) {
  const capabilities = pick([[], ["read", "grep"], ["*"], ["fs:read:a", "model:call:x"], ["bash"],
    ["FS:WRITE:dir\\..\\out"], ["fs:write: ./notes "], ["fs:write:./~home"], ["fs:write:dir/../.."],
    ["fs:write:other:source"], ["fs:write:\\\\server\\path"], ["fs:write:foo/\\%ROOT%/out"],
    ["fs:write:foo%%/out"], ["fs:write:C:root"], ["JJ:STATUS:workspace"]])
  const declaration = pick([undefined, null, "malformed", {
    reads: pick([undefined, [], ["a", "b"], {}, [123]]),
    writes: pick([undefined, [], ["out"], "out", [true]]),
    mode: pick([undefined, "hermetic", "expected", true, "bad"]),
    onConflict: pick([undefined, "serialize", "lane", "fail", "typo"]),
    tier: pick([undefined, "sealed", "compensable", "irreversible", 7]),
  }])
  const projected = (x: unknown) => x === undefined ? undefined : typeof x === "string" ? x : "unreadable"
  const paths = (x: unknown) => x === undefined ? undefined :
    Array.isArray(x) && x.every(value => typeof value === "string") ? x : "unreadable"
  const normalized = declaration === undefined ? undefined : typeof declaration !== "object" || declaration === null ? "unreadable" : {
    reads: paths(declaration.reads), writes: paths(declaration.writes), mode: projected(declaration.mode),
    onConflict: projected(declaration.onConflict), tier: projected(declaration.tier),
  }
  const expected = projectEffects({ capabilities, declaration: normalized })
  const result = Bun.spawnSync([binary, "registry", "project-effects"], {
    stdin: Buffer.from(JSON.stringify({ capabilities, declaration })),
  })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.deepEqual(JSON.parse(result.stdout.toString()), expected, JSON.stringify({ capabilities, declaration }))
}
console.log("Compared 240 authority projections with the pinned Smithers registry.")
