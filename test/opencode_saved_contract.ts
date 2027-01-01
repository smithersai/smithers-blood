// The harness writes these two digest-pinned modules to a private directory.
// No report text is turned into source. Graph discovery already happened.
import { runBatches, selectFileTests } from "./bun.ts"
import { HistoryIndex, sigmoid, structuralPrior } from "./blood.ts"

const { model, bun, suite } = await Bun.stdin.json()
const files = new Map()
const depths = new Map()
for (const { file, project, distance } of bun.tests) {
  files.set(project === "." ? "package.json" : project + "/package.json", "")
  if (distance >= 0) depths.set(file, distance)
}
const options = {
  files, changed: bun.changed, commit: bun.commit, at: bun.at,
  cache: { tests: bun.tests.map(row => row.file), affected: () => depths, syntaxHits: 0, syntaxMisses: 0 },
}
const plan = selectFileTests({ ...options, threshold: bun.threshold, model })
const disabled = selectFileTests({ ...options, threshold: 0 })

// Record only the grouping and relative argv. This host cannot execute
// processes. Its sentinel status and all timings are discarded.
const grouping = await runBatches(false, "/", { execute: async () => 73 }, undefined,
  plan.decisions.filter(row => row.run))
const batches = grouping.batches.map(({ project, files }) => ({ project, files }))
const history = new HistoryIndex()
const tests = suite.candidates.map(candidate => ({
  target: candidate.target,
  score: sigmoid(structuralPrior(history.extract(suite, candidate)).logOdds),
}))
console.log(JSON.stringify({ plan, disabled, batches, tests }))
