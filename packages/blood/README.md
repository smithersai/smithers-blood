# Blood test evidence

The Blood plugin ranks individual tests, including tests that share a file.
A change to a function can reach a test through several calls. The compiler
supplies that distance. A previous VM trace can strengthen the signal when
the test actually called a function in a changed file. Every decision remains
"run". Keep the project's full checks.

## Try it

Use Blood 0.0.30 on macOS arm64 or Linux x86-64 with Clang, Python 3 and the
workspace dependencies in the [root guide](../../README.md). Keep the
matching compiler on PATH. From the repository root, run the small fixture.

```sh
blood pkg fetch
mkdir -p dist
blood build ci.main -o dist/smithers-ci
python3 test/blood_e2e.py dist/smithers-ci
export BLOODY_CI="$PWD/dist/smithers-ci"
```

Expect "Blood evidence and cold-start scores verified". The fixture changes
a function with an ensures clause. Only one of two sibling tests reaches it,
through a helper that mutates an argument. The fixture also checks that a real
assertion failure exits 1 and keeps its trace. It replays the compiler's JSON
for a Unicode test name and a long trace, rejects mismatched observations and
verifies that a one-run profile leaves the scores unchanged.

Blood 0.0.30 requires native execution for allocator checks and the VM for
`--trace`. Run the two passes separately. Keep `BLOOD_RT_SCRUB=1` on native
tests. For VM tracing, unset both `BLOOD_RT_SCRUB` and `BLOOD_RT_NOCACHE`.
Either allocator flag can cause the compiler to refuse the trace. The CLI
reports that conflict on stderr and exits 2 without a plan. It never
disables allocator checks on behalf of the caller.

## Collect whole-run coverage

Build a separate compiler with the [VM patch](compiler/blood-0.0.30.patch).
The script reads the pinned [Blood 0.0.30 source](https://github.com/anomalyco/blood/tree/c28f09053cb2fdabfd3bd6ee6aa8222ad3614309)
from a local Git repository. It stages its own copy, builds the compiler
and seals a matching standard library. Keep the stock compiler on PATH
for the initial build and use a fresh output directory.

```sh
git clone --depth 1 --branch v0.0.30 https://github.com/anomalyco/blood.git dist/blood-upstream
sh packages/blood/compiler/build.sh dist/blood-upstream dist/coverage
export PATH="$PWD/dist/coverage/bin:$PATH"
REQUIRE_BLOOD_COVERAGE=1 python3 -B test/blood_e2e.py dist/smithers-ci
```

Run the same `predict blood collect` commands below with this PATH.
Use this compiler for both the prior report and the later change. A
different compiler hash invalidates the prior. The TypeScript collector
also reads this compiler's JSON. A report with many tests can reach the
collector's byte limit. Collect fewer tests per request in that case.

Each `evidence.traces[].coverage` entry reports one compiled function or
constant initializer. Read `events` to count all VM events in that function
and `calls` to count call events. The entry wrapper may execute without a
call. Each `edges` entry has a `source`, `target` and `hits`. A zero is
an observed absence in this run. An absent inventory means only the older
history is available. See the [counting rules](ANALYSIS.md#whole-run-counters).

The `truncated` flag still describes ordered history, which holds up to
256 events. With coverage present the plugin uses all prior calls for
overlap, including helpers last seen before that window. Neither the
coverage nor the outcome of the current run affects its own ranking.

## Verify an entire native test list

The [OpenCode ai profile](../../docs/opencode.md#check-the-pure-ai-package) calls `blood.workspace_plan` with an explicit private directory and compiler environment. The API takes a commit, time, changed paths and an execution flag. The planner gathers check, symbol and listing evidence before any native test runs. With execution enabled it requires a complete guarded workspace result. Each test must match the original workspace listing exactly once. An assertion failure remains a test result. An incomplete or contradictory run returns a collection error and no report.

```sh
blood test --guard --engine native packages/blood
python3 -B test/opencode_ai_e2e.py dist/smithers-ci
```

## Use in a Blood workspace

Run from a trusted project root with its dependencies installed. Substitute
the checked-out revision, prediction time in Unix milliseconds and changed
repository-relative paths. Include removed files. Supply an empty list after
the delimiter only for a known empty change.

```sh
"$BLOODY_CI" predict blood collect demo 100 -- src/limit.blood
blood test --list
env -u BLOOD_RT_SCRUB -u BLOOD_RT_NOCACHE "$BLOODY_CI" predict blood collect demo 100 --trace clamped -- src/limit.blood > prior.json
```

The first command checks the workspace, maps symbols and lists tests. It runs
no tests. Each repeated --trace executes one uniquely named test on the VM.
Use a clean, isolated checkout without credentials. Exit 1 means a traced test
failed. Exit 2 indicates an invalid request, refusal or collection failure.
For an unknown test, use its exact qualified name from the listing. A test
requiring unsupported VM services still needs its native test run.

A slash can be part of a test name, as in OpenCode's AI stream and worker
tests. Quote the complete name from the workspace listing. Before executing
any trace, the collector asks Blood to list the selection for each operand.
It must resolve to the same single test ID, path and name in the same
snapshot. A directory that selects a different test fails this check. The
[compiler fixture](../../test/blood_e2e.py) covers both `event/delta` and
`send/recv` names and a directory collision.

On a later revision, pass the previous JSON with --baseline. The time must
follow the recorded completion, and both runs must use the same compiler
and target. For example, use the following in a Git checkout.

```sh
now=$(python3 -c 'print(__import__("time").time_ns() // 1000000)')
"$BLOODY_CI" predict blood collect "$(git rev-parse HEAD)" "$now" --baseline prior.json -- src/limit.blood
```

Use --profile FILE to import a matching Blood machine profile. Generate it
separately, for example with "blood --json profile --static main > census.json".
Runtime profiling executes the entry. The importer compares the reported head
and compiler prefixes and target triple. Use profiles from the same checkout.
Short identifiers cannot authenticate an artifact. Entry costs stay separate
from per-test scores.

## Interchange and interpretation

- The public Blood functions are "blood.analyze(json)" for pure replay and
  "blood.evidence(args)" for collection through injected services. The command
  "smithers-ci predict blood analyze" accepts the raw JSON request on stdin.
  It contains commit, at, changed, check, map, listing, reaching, traces and
  optional baseline and profile. Supply the JSON results of check, map
  --outline --sig --all, test --list, test --list --all-reaching PATH... and
  one test --trace NAME per requested test. Use null for unavailable reaching.
- Each result wraps a smithers.blood.v1 evidence object with completedAt and
  decisions sorted by the untrained structural prior. The TypeScript CLI
  accepts either the wrapper or evidence alone via "smithers-ci predict blood
  --data report.json --json". It applies the local predictive store and policy.
  Neither command selects the OpenCode model for Blood by default.
- The classifier receives evidence.change. Exactly edited tests and tests
  affected by uncertain inputs are mandatory. A manifest, non-source input
  or refused reachability query makes all candidates mandatory. Missing
  observations never establish coverage. Mixed snapshots fail validation.
- Symbol overlap is the fraction of distinct previously called definitions
  in changed files among those still identifiable by unique name and file.
  Repeated calls count once. Repeated change paths keep their first position.
  Current outcomes, current VM events and machine
  profiles are excluded from the current score.
- The trace keeps ordered steps, calls, returns and branch destinations.
  Other event kinds are labeled Other. A block of -1 means no destination
  was reported. Blood 0.0.30 retains the last 256 events. The importer checks
  that the retained length agrees with the count, that steps stay in order,
  and that the VM stop and pass/fail counters agree. A failed assertion can
  report zero total steps and still have an event history.
- For a complete trace the first call must identify the listed test. A
  successful trace must also retain the selected test's return before the
  wrapper returns, even when the entry call fell outside the ring. A failed
  assertion inside a helper can instead identify the test by its stack
  frame. Frame data stays out of the report. A truncated failure without
  the matching return contributes zero symbol overlap on replay. These
  consistency checks cannot authenticate a supplied report. Use trusted
  sources for prior evidence.
- Calls and branch destinations are observations from one executed case.
  Static reachability describes possible dependencies. Use the inventory
  for compiled edge counts. A missing call in a truncated history alone
  is inconclusive. Definitions include complexity, fan-in, fan-out
  and signature markers. These markers describe declarations. They cannot establish
  runtime effects or identify a particular change.
- Reports include paths, test names, symbols and revision identifiers. Store
  them privately. They exclude raw source, compiler diagnostics, process
  output and replay tokens. The collector caps each subprocess at 120 seconds
  and 16 MiB per stream and limits its input document to 64 MiB.

Use [the paired benchmark](../../bench/BLOOD.md) to train Blood-specific
models with `predict blood fit` and score rows with `predict blood infer`.
Both commands accept the same JSON as the TypeScript and VibeLang plugin.
They leave live ranking and the database unchanged.

To [put a likely failure first](../../bench/BLOOD.md#ranking-the-first-failure),
pass the size of each training revision in `rankGroups`. The static model
uses the proposed implementation diff, prior test text and reachability.
Collect a baseline without `--trace` and score all candidates in order
with `rankedStatic.json`. Use `ranked.json` only with prior passing whole-run
coverage. It returns a prediction per trace. Both weight files use
`editRelevance.v1` and the same inference command.

Remove stored JSON when finished. Discard incompatible reports and regenerate
them after a compiler change. See the [analysis guide](ANALYSIS.md) for
additional compiler, verification and profiling techniques.
