// Mirrors ci.select_file_tests for the enabled model in this recorded plan.
// The original reason also identifies mandatory files without the project config.
export function reasonAt(file, cutoff) {
  if (file.distance === 0) return 'edited'
  if (file.reason === 'mandatory') return 'mandatory'
  return file.score >= cutoff ? 'flagged' : 'predicted-skip'
}

export function compareSelection(files, cutoff) {
  const added = [], removed = []
  let count = 0
  for (const file of files) {
    const included = reasonAt(file, cutoff) !== 'predicted-skip'
    if (included) count++
    if (included !== file.run) (included ? added : removed).push(file)
  }
  return { count, added, removed }
}

// Cross one distinct score at a time, keeping ties together. To exclude the
// lowest scoring group we must move *past* its score, since equality runs.
export function adjacentCutoffs(files, cutoff, maximum) {
  let more = null, lowest = null, next = maximum
  for (const file of files) {
    if (file.distance === 0 || file.reason === 'mandatory') continue
    const score = file.score
    if (score < cutoff) {
      if (more === null || score > more) more = score
    } else if (lowest === null || score < lowest) {
      if (lowest !== null) next = lowest
      lowest = score
    } else if (score !== lowest && score < next) {
      next = score
    }
  }
  return { more, fewer: lowest === null || lowest === maximum ? null : next }
}
