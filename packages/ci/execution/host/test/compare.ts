// Optional development check against a supplied checkout of Smithers. The
// Blood tests run without Bun, the upstream repository or network access.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve, join } from "node:path"

if (!process.argv[2]) throw Error("Expected a Smithers packages/ci directory")
const root = resolve(process.argv[2])
const { deriveCommit } = await import(join(root, "src/execution/DeriveFlow.ts"))
const { Journal, Observation } = await import(join(root, "src/ports/index.ts"))
const { answer, stateDigest, canonicalDigest } = await import(join(root, "src/chain/index.ts"))
const Effect = await import(Bun.resolveSync("effect/Effect", root))
const source = readFileSync(join(import.meta.dir, "../src/derive_tests.blood"), "utf8")
const data = [...source.matchAll(/std\.json\.decode<std\.json\.Value>\(r#"(.*)"#\)/g)]
assert.equal(data.length, 2)
const [inspection, analysis] = data.map(match => JSON.parse(match[1]))
const expected = [...source.matchAll(/^ +"([a-f0-9]{64})",$/gm)].map(match => match[1])
assert.equal(expected.length, 5)
const init = {
  tenant: "tenant", repo: "repo", line: "main",
  issuers: [{ id: "host", capabilities: ["inspect", "analyze"] }]
}
let state = null
let facts = []
const decisions = []
const transcript = []
const journal = {
  load: () => Effect.succeed(state),
  commit: step => Effect.sync(() => {
    state = step.state
    facts = step.facts
    if (step.decision != null) decisions.push(step.decision)
  })
}
for (let i = 0; i < expected.length; i++) {
  const commit = {
    oid: i === 0 ? "c" : "c" + i, tree: "t", parents: [i === 0 ? "base" : i === 1 ? "c" : "c" + (i - 1)],
    order: 7 + i, diff: null
  }
  for (const mode of ["key", "issuer", "tree", "graph", "analysis", "valid", "duplicate"]) {
    const observer = {
      inspect: (key, d) => Effect.succeed(answer(mode === "key" ? "stale" : key,
        mode === "tree" ? "other" : d.tree, mode === "issuer" ? "other" : "host", inspection)),
      analyze: (key, d) => Effect.succeed(answer(key, mode === "graph" ? "other" : d.graph,
        "host", mode === "analysis" ? null : analysis))
    }
    const result = await Effect.runPromise(deriveCommit(init, commit).pipe(
      Effect.provideService(Observation, observer), Effect.provideService(Journal, journal)
    ))
    transcript.push([result, stateDigest(state), canonicalDigest(decisions), facts])
  }
  assert.equal(canonicalDigest(transcript), expected[i], "diverged at " + commit.oid)
}
console.log("Matched all", transcript.length, "derivations, checkpoint digests, decision histories and facts")
