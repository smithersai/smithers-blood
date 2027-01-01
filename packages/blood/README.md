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
assertion failure exits 1 and keeps its trace.

## Use in a Blood workspace

Run from a trusted project root with its dependencies installed. Substitute
the checked-out revision, prediction time in Unix milliseconds and changed
repository-relative paths. Include removed files. Supply an empty list after
the delimiter only for a known empty change.

```sh
"$BLOODY_CI" predict blood collect demo 100 -- src/limit.blood
blood test --list
"$BLOODY_CI" predict blood collect demo 100 --trace clamped -- src/limit.blood > prior.json
```

The first command checks the workspace, maps symbols and lists tests. It runs
no tests. Each repeated --trace executes one uniquely named test on the VM.
Use a clean, isolated checkout without credentials. Exit 1 means a traced test
failed. Exit 2 indicates an invalid request, refusal or collection failure.
For an unknown test, use its exact qualified name from the listing. A test
requiring unsupported VM services still needs its native test run.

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
  Repeated calls count once. Current outcomes, current VM events and machine
  profiles are excluded from the current score.
- The trace keeps ordered steps, calls, returns and branch destinations.
  Other event kinds are labeled Other. A block of -1 means no destination
  was reported. The VM may return only the last 256 events. Check truncated
  before interpreting counts. Definitions include complexity, fan-in, fan-out
  and signature markers. These markers describe declarations. They cannot establish
  runtime effects or identify a particular change.
- Reports include paths, test names, symbols and revision identifiers. Store
  them privately. They exclude raw source, compiler diagnostics, process
  output and replay tokens. The collector caps each subprocess at 120 seconds
  and 16 MiB per stream and limits its input document to 64 MiB.

This is an opt-in plugin. It creates no model or database migration.
Remove stored JSON when finished. Discard incompatible reports and regenerate
them after a compiler change. See the [analysis guide](ANALYSIS.md) for
additional compiler, verification and profiling techniques.
