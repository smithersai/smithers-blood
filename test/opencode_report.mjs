// Run with node test/opencode_report.mjs [opencode-report.json] or Bun.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { adjacentCutoffs, compareSelection, reasonAt } from '../examples/opencode/cutoff.mjs'

const maximum = 0.02
const files = Object.freeze([
  { file: 'edited', distance: 0, score: 0, reason: 'edited', run: true },
  { file: 'required', distance: -1, score: 0.001, reason: 'mandatory', run: true },
  { file: 'top', distance: 3, score: 0.018, reason: 'flagged', run: true },
  { file: 'equal', distance: 2, score: 0.009, reason: 'flagged', run: true },
  { file: 'low', distance: 4, score: 0.00899999, reason: 'predicted-skip', run: false },
  { file: 'tie', distance: -1, score: 0.00899999, reason: 'predicted-skip', run: false },
].map(Object.freeze))

// The last three scores display identically at three fractional digits.
assert.deepEqual(compareSelection(files, 0.009), { count: 4, added: [], removed: [] })
assert.equal(reasonAt(files[3], 0.009), 'flagged')
assert.equal(reasonAt(files[4], 0.009), 'predicted-skip')
assert.deepEqual(adjacentCutoffs(files, 0.009, maximum), { more: 0.00899999, fewer: 0.018 })
assert.deepEqual(compareSelection(files, 0.00899999), { count: 6, added: files.slice(4), removed: [] })
assert.deepEqual(compareSelection(files, maximum), { count: 2, added: [], removed: files.slice(2, 4) })
assert.equal(adjacentCutoffs(files, maximum, maximum).fewer, null)
assert.equal(adjacentCutoffs(files, 0, maximum).more, null)
assert.equal(adjacentCutoffs([], 0, maximum).fewer, null)

// Walk every attainable selection, comparing exact membership with the
// native decision rule. The two arrows must never stall on a tied score.
function exercise(decisions, threshold) {
  const baseline = JSON.stringify(decisions)
  assert.deepEqual(compareSelection(decisions, threshold), {
    count: decisions.filter(d => d.run).length, added: [], removed: [],
  })
  const scores = new Set(decisions.filter(d => !['mandatory','edited'].includes(d.reason)).map(d => d.score))
  for (const direction of ['more', 'fewer']) {
    let boundary = direction === 'more' ? maximum : 0
    let remaining = scores.size + 1
    while (boundary !== null) {
      assert.ok(remaining-- > 0)
      const runs = d => d.distance === 0 || d.reason === 'mandatory' || d.score >= boundary
      const trial = compareSelection(decisions, boundary)
      assert.equal(trial.count, decisions.filter(runs).length)
      assert.deepEqual(trial.added, decisions.filter(d => !d.run && runs(d)))
      assert.deepEqual(trial.removed, decisions.filter(d => d.run && !runs(d)))
      const next = adjacentCutoffs(decisions, boundary, maximum)[direction]
      if (next !== null) {
        const count = compareSelection(decisions, next).count
        assert.ok(direction === 'more' ? count > trial.count : count < trial.count)
      }
      boundary = next
    }
  }
  assert.equal(JSON.stringify(decisions), baseline)
}

exercise(files, 0.009)
if (process.argv[2]) {
  const plan = JSON.parse(readFileSync(process.argv[2], 'utf8'))
  exercise(plan.decisions, plan.threshold)
  console.log('Verified', plan.total, 'recorded decisions at every distinct score.')
}
console.log('Cutoff equality, ties, mandatory and edited files, reset and immutable decisions passed.')
