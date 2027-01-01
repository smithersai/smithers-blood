// Offline oracle for the generated inputs, training and scores. The Python
// harness provides only reviewed, pinned excerpts from Smithers 1737ced2.
import { decide, HOST_FEATURE_COUNT, initialClassifier, learn } from "./Classifier.ts"
import { canonicalDigest as digest } from "./Math.ts"
import { changesOf, MODES, SCORED, targetIds, WARMUPS } from "./generator.ts"

const changes = changesOf(6301, WARMUPS + SCORED)
const rows = []
let classifier = initialClassifier()
if (targetIds.length !== 100 || HOST_FEATURE_COUNT !== 62) throw Error("different classifier")

for (let n = 0; n < changes.length; n++) {
  const i = n - WARMUPS
  const warm = i < 0
  const change = changes[n]!
  const oid = warm ? "c" + n : "s" + i
  const commit = {
    oid, tree: warm ? "t" + n : "tree-" + oid,
    parents: n === 0 ? [] : ["c" + (warm ? n - 1 : WARMUPS - 1)],
    order: warm ? n : WARMUPS,
    diff: digest(["diff", warm ? n : oid]),
  }
  // Graph and step identities on warmup are immaterial to the features,
  // scores and training gradient. The oracle does not attest frame identities.
  const result = decide({
    classifier, enrichment: { userHints: [], externalContext: [] },
    commit, analysis: {
      diffKnown: true, changedFiles: change.touched.map(id => "src/" + id + ".ts"),
      units: targetIds.map(unit => ({ unit, durationMs: 1040, values: change.values.get(unit)! })),
      assumptions: [],
    },
    units: targetIds, epoch: 0, stepId: digest(["bench", i]), graph: digest(["graph", i]), assumptions: [],
  })
  const decision = result.decision
  const mode = warm ? "warmup" : MODES[i % 3]
  const selected = mode === "candidate" ? change.touched.length : targetIds.length
  const failed = warm ? Math.min(2, selected, change.touched.length) : decision.scores.filter(row => row.rank < selected && row.unit === change.touched[0]).length
  rows.push([oid, mode, change.touched, decision.features, digest(decision.scores), selected, failed])
  if (warm) {
    const failing = new Set(change.touched.slice(0, 2))
    classifier = learn(result.classifier, {
      decisionId: decision.id, oid, outcomes: targetIds.map(unit => failing.has(unit)
        ? { unit, status: "failed", tries: ["fail"] }
        : { unit, status: "passed_fresh", tries: ["pass"] }),
    }, n)
  } else if (decision.abstain !== null) throw Error("abstained " + oid)
}

if (classifier.positives !== 39 || rows.length !== 1020) throw Error("incomplete oracle")
console.log(digest(rows))
