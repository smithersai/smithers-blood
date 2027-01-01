// Optional oracle. Production and workspace tests use only Blood.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { join, resolve } from "node:path"

if (!process.argv[2]) throw new Error("Expected a Smithers flows/capability directory")
const api = await import(join(resolve(process.argv[2]), "src/CapabilitySet.ts"))
const source = readFileSync(join(import.meta.dir, "../src/containment_tests.blood"), "utf8")
const patterns = (block: string) =>
  [...block.matchAll(/Capability(?:Pattern)? \{ action: "([^"]+)", resource: "([^"]+)" \}/g)]
    .map(([, action, resource]) => ({action, resource}))

const groups = [...source.matchAll(/^        \[([^\]]*)\],$/gm)].map(([, body]) => patterns(body))
const requests = patterns(source.split("let requests = [")[1].split("let expected = [")[0])
const expected = [...source.matchAll(/"([01]{70})"/g)].map(match => match[1])
assert.deepEqual([groups.length, requests.length, expected.length], [10, 14, 56])
const sets = [api.fromGroups([]), ...groups.map(group => api.fromPatterns(group))]
for (let i = 0; i < groups.length; i++) {
  for (let j = 0; j < i; j++) sets.push(api.fromGroups([groups[i], groups[j]]))
}
for (const [index, inner] of sets.entries()) {
  const actual = [
    ...sets.map(outer => api.within(inner, outer)),
    ...requests.map(request => api.allows(inner, request))
  ].map(Number).join("")
  assert.equal(actual, expected[index], "capability set " + index)
}
console.log("Matched 3,136 containment proofs and 784 capability decisions")
