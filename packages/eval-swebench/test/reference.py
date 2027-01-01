"""Link the reviewed pure folds and comparisons into a synthetic JS/TS oracle."""
from pathlib import Path
import subprocess
import sys

PIN = "ab9230be5db134584945d7306f01fb7b9ed36cc0"
ROOT = "packages/smithers/agent/harness/benchmarks/swebench"


def source(name, extension="mjs"):
    return subprocess.check_output(
        ["git", "-C", sys.argv[1], "show", f"{PIN}:{ROOT}/{name}.{extension}"], text=True
    )


def between(text, start, stop):
    i = text.index(start)
    return text[i:text.index(stop, i)]


def function(text, name):
    i = text.index(f"export const {name} =")
    return text[i:text.index("\n}", i) + 2] + "\n"


# Use original JSONL splitting and accounting, with an in-memory source
# replacing the filesystem prelude. Keep dataset, wait and CLI code out.
manifest = source("lib/fullbench-manifest")
folds = between(manifest, "export const DONE_STATES", "  let text\n")
folds += '  const text = inputs.get(path)\n' + manifest[manifest.index("  const lines = text.split"):]
excluded = source("lib/excluded")
population = between(excluded, "export const isExcluded", "/**\n * Both denominators")
arms = source("compare-arms")
queue = source("lib/codex-backfill-queue")
arms = between(queue, "export const EVAL_ERROR", "/**\n * The population split") + \
       between(arms, "export const NOT_A_GRADING", "const percent =")
runs = between(source("compare-runs"), "export const CRITERIA", "const verdictCell")
report = source("fullbench-report")
summary = function(report, "spendByInstance") + function(report, "wilson") + function(report, "summarise")
summary = summary.replace(between(summary, "  const dataset =", "  const repoOf"), "  const dataset = []\n")
summary = summary.replace(between(summary, "  const waits =", "  const waitRows"), "  const waits = {rows: []}\n")
# The wave scorecard's aggregate starts after all measurements have
# already been collected. Link only its pure expression and stamp logic.
scorecard = source("scorecard", "ts")
wave = '\n'.join([
    between(scorecard, "const callout =", "const verdicts ="),
    "const waveOf = (measurements, stamp) => {",
    "const pinned = stamp === undefined ? {} : { stamp }",
    "const rows = measurements.map(row => ({...row, callout: row.baseline === undefined ? "
    "'no baseline' : callout(row.quality.verdict, row.baseline.verdict)}))",
    between(scorecard, "const sum = (values:", "// ----------------"),
    between(scorecard, "const stamped =", "writeFileSync("),
    "return {aggregate, subject, callouts: rows.map(row => row.callout)} }",
])
code = '\n'.join([
    'const inputs = new Map(), EXCLUDED = new Map()', folds, population, arms, wave,
    'const compareRuns = (() => {', runs, 'return compare })()',
    'const fullReport = (() => {', summary, 'return summarise })()',
]).replace("export const ", "const ")
for forbidden in ["import ", "require(", "process.", "readFile", "writeFile", "readJson(", "existsSync", "execFile", "fetch("]:
    if forbidden in code:
        raise ValueError(f"Unexpected operation in linked source: {forbidden}")
print(code)
print(Path(__file__).with_name("scenarios.mjs").read_text())
