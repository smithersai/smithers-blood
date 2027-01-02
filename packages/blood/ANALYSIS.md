# Blood evidence for Smithers test ordering

This is a collection and interpretation guide for Blood 0.0.30 (`#76630ce8`, store vintage `#0a10e4f8`).
It describes compiler capabilities and candidate signals for native Blood and TypeScript/VibeLang consumers.
Check each consumer's interface for the subset it accepts.

## Start with one changed definition

Run from a fixed checkout with the matching toolchain, lockfile and dependencies available locally.
Use a separate Blood store per checkout. Run `check` first to establish the accepted snapshot.
Replace `twice`, `edges` and `main` with names returned by the compiler.

```sh
blood --version
blood --frozen --json check
blood --frozen --json map --outline --sig --all
blood --frozen --json map --deps
blood --frozen --json show --callers --kind all --all twice
blood --frozen --json test --list
blood --frozen --json test --all-reaching --list twice
```

In a small package, `main` calls `twice(5)` and test `edges` checks `twice(4)` and `twice(12)` on opposite sides of a guard.
The outline reports 11 expressions, complexity 2 and one caller for `twice`.
The caller query includes both the function and the test. The reaching list picks `edges` at depth 1 with reason `TransitiveDef` and executes zero tests.
Keep the caller count, caller identities and test membership separate. A list supplies candidates only.

| Question | Evidence to collect | Interpretation |
| --- | --- | --- |
| Which declarations changed? | Compare base and head `outline[]` by package, file, kind and resolved name. Compare `visibility`, `sig`, `exprs`, `cc`, `callers`, `callees` and `wrapper`. | Same signatures and counts can hide body edits. Use the source diff to establish touched definitions. Retain deleted definitions on the base side. |
| Which consumers depend on them? | Query `show --callers` separately with `--kind calls`, `types`, `traits` or `impls`. Preserve binding, path, kind and depth. Inspect generated code with `show --expanded SYM`. | Separate direct calls, type references and dispatch changes. Use both revisions for removed edges. Record ambiguity explicitly. |
| How wide is the change? | `blood --json pkg graph` for workspace members, `map --deps` for modules and cycles, `map --hotspots` for ranked definitions. | Count affected modules and distinct dependents. Deduplicate definitions appearing under multiple hotspot metrics. Empty module dependencies can coexist with local calls. |
| Which tests are candidates? | Join each changed symbol's reaching list to the workspace list by ID, path and name within the snapshot. Keep reason, minimum depth and count of distinct changed symbols reaching each test. | File selection can start with siblings and one-hop callers. Use `--all-reaching` for wider selection. An absent path gives no assurance about fixtures or external inputs. |

`map --kind test --all --outline` returned a bare array in this release. The general outline returned an object.
Use `test --list` for runnable names. In the example, `sample.twice` failed lookup and `sample.edges` caused a trace refusal.

## Interpret language changes

Use signatures, declarations, manifests and checked diagnostics together. The following features require identifying the relevant source construct.
Keep a changed declaration distinct from a compiler rejection and a runtime observation.

| Boundary | Blood rule | What to distinguish per changed symbol or package |
| --- | --- | --- |
| Effects | `needs` lists services or composite layers. `provide` wires implementations. Inline callbacks inherit ambient services. Stored function pointers carry no ambient effects. | Added and removed services, provider substitutions, wrapper order and callback sites. An empty entry signature can hide locally provided services. |
| Failures | `fails` lists error types. Callers propagate, catch or default. Layer operations may narrow failures. Trait implementations must match the declared row. | Changed error variants and handlers, `unhandled_failure`, `non_exhaustive_match` and `invalid_pattern_guard`. Track cleanup paths separately. Traps skip deferred actions. |
| Authority | `caps` bounds host wiring and delegation. Omission defaults to all locally and none for fetched packages. Tests also get `test_caps`. Caller-supplied services can cross that boundary. | Compare member ceilings, `Dep.caps`, transitive `Grant.via`, test dependencies and providers. `Host` charges demanded members lazily. A grant alone cannot establish use. |
| Native interfaces | Foreign services and exports depend on FFI declarations. External dependencies require appropriate grants. | Diff `ffi.symbols`, `allow_ffi`, `allow_callbacks`, link inputs, ABI layouts and target guards. Keep platform and native test coverage explicit. |
| Ownership | Plain parameters borrow, `mut` grants exclusive access and `move` transfers ownership. Views track origins to last use. Linear resources require one consumption. | Diff modes, `from` origins, `Copy`, linearity and cleanup. Group `use_after_move`, `live_view`, `view_escapes`, `region_escape_return` and `linear_not_consumed` by rule. |
| Refinements | For `type Percent = u64 where self <= 100`, literals and path guards can establish the bound. `Percent(n)` traps on violation. `Percent.check(n)` returns an option. | Compare bounds, guards and construction paths. Exercise the boundary and its neighbors. Distinguish `type_mismatch` from a runtime trap. |
| Contracts | Free-function `requires` checks callers on entry. `ensures` checks the callee on successful exit and skips `fail`. Some literal violations are rejected statically. | Separate `contract_violation_static` from caller and callee traps. Generic comparisons in contracts can require concrete totality checks during build or test. |
| Numeric and memory checks | Release builds keep overflow checks by default. `@overflow(wrap)` masks shifts and wraps arithmetic. Division by zero still traps. Integer conversions wrap. | Track changed indexing, UTF-8 boundaries, narrowing and overflow policy. Compare `bounds_check`, `utf8_boundary` and `integer_overflow` independently. |
| Concurrency | Scopes join on exit. Forked tasks are linear. Parallel callbacks require shareable services. Deterministic VM fibers use virtual time. Native deterministic forks run inline. | Distinguish provider, cancellation path, worker width, target and engine. Native pool behavior needs native testing. |

## Diagnostics and compiler cost

- Run `blood --json --all-errors check`, `blood --json lint` and `blood --json lint --dead --entry main` separately. Retain lint configuration and entry scope. Advice alone can exit 0.
- In 0.0.30, checker `diagnostics` are rendered strings. Extract only recognized codes, keep an unknown count and avoid multiplying cascading errors. A host refusal can return `error` without diagnostics. Preserve exit status and stage.
- Measure compiler work with `blood --self-profile-json check` or `blood --self-profile-trace phases.json check`. Compare `cold`, `seal_hit`, `rechecked`, `rebuilds`, `peak_rss_bytes` and `work` counters under matched cache conditions. A warm sample reported three definitions with zero rechecks. `proof_hits` measures compiler work and conveys no program verdict.

## Runtime evidence for later predictions

```sh
env -u BLOOD_RT_SCRUB -u BLOOD_RT_NOCACHE BLOOD_NO_VERDICT_CACHE=1 blood --json test --trace edges
blood --json test --seeds 0:64 property_name
blood --json test --fuzz 50 property_name
env -u BLOOD_RT_SCRUB -u BLOOD_RT_NOCACHE blood --json test --trace --replay "$TOKEN"
BLOOD_RT_SCRUB=1 blood --json test --engine native --release --guard edges
```

- **VM traces.** Trace one resolved case, adding `--seed N` for a seeded test. Keep engine, tier, cone, stop reason, steps, event count and history length. History retains at most the last 256 events. Count observed calls and distinct `(symbol, Branch.to_bb)` destinations within the same build. On the stock compiler, missing spans and truncated history preclude complete line or branch coverage.
- **Example.** The `edges` trace completed in 40 steps with 43 events. Two calls to `sample:twice` reached four distinct branch destinations. All spans were null and `observation.edges` was zero. Use the event history for this measurement.
- **Search.** Use a suitable seeded property for the sweep and VM fuzzing. `--fuzz 50` budgets candidates per target, while `--fuzz 30s` budgets time. Keep cases run, budget exhaustion, corpus, milestones, probes and confirmations separate. Replay a runner `bt1_` token alone. Keep failure inputs and replay tokens out of features.
- **Verification.** With `pkg/verify`, distinguish property and differential checks, reachability assertions, mutation checks and model exploration. Preserve the model, bounds and verdict category (`Proved`, `Bounded`, `Sampled`, `Violated`, `Unknown`). `try_*` and simulation results require explicit assertions. Use the library's own replay interfaces for its tokens.
- **Native checks.** Run `--asan`, `--tsan` or `--ubsan` separately from each other and `--guard`. UBSan covers C/Objective-C. Keep engine refusals, skipped cases, cached results and timeouts distinct from executed passes.

### Whole-run counters

The optional [instrumented compiler](README.md#collect-whole-run-coverage)
counts events before the history ring overwrites its oldest entry. Counters
are enabled on traced VM runs. Memory for counters scales with the number
of compiled functions and distinct visited edges. The JSON also enumerates
unvisited successors of each Blood intermediate representation (BIR)
block. It includes library code and compiler helpers in the compiled test,
so coverage of this inventory describes that test's program.

- Count functions with positive event counts. Distinct IDs can share a
  displayed symbol. The ID space includes constant initializers.
- Count directed edges by function ID, source block and target block.
  Branches include jumps and loop back edges. Switch arms reaching the
  same block from the same source share one edge. Unreachable blocks can
  have successors. Positive hits indicate execution. A zero does not
  establish that the edge is reachable.
- For comparisons with older traces, merge destinations by symbol and
  target. The same destination can have several predecessors. Never join
  IDs or block numbers across builds. Source spans may still be absent.

Both adapters check unique IDs and edges, total events, available counts
for every saved symbol and branch destination, and a call to the selected
test. A short history must balance exactly. Long runs preserve counts
without retaining the order of evicted events. These checks establish
internal consistency. Use a trusted compiler to establish completeness.

### Check the trace before using it

Blood 0.0.30 records traces in the VM and runs allocator checks natively. Combining
`--trace` with either `BLOOD_RT_SCRUB=1` or `BLOOD_RT_NOCACHE=1` produces a
refusal, zero executed tests and no observation. The collector returns exit
2 without a plan. Run both commands separately as shown above.

For a complete trace, compare its first call with the selected test. Check that
steps are ordered, the reported outcome agrees with the stop reason, and the
history contains exactly the reported number of events up to the 256-event
limit. Check the compiler's choice ID, file and test name against the same
workspace listing. Cached results, listing exclusions, a spent budget or an
unknown stop reason cannot establish a fresh completed observation.

Blood 0.0.30 may drop the entry call in a long run. On success the last
test return before `entry.report` still names the test. An assertion that
stops in a helper can identify the test through its frame next to the
wrapper. Keep frame data out of v1. Without those frames, a truncated
failure lacking the matching return contributes no prior symbol overlap.
The recorded calls and destinations describe one execution and cannot
establish a percentage of source lines or branches covered.

The [installed compiler fixture](../../test/blood_e2e.py) traces a Unicode
test name across that limit, rejects a sibling's substituted history and
conflicting event counts, and verifies that listing a changed file twice does
not alter the score. It also checks that a one-run profile supplies no
additional per-test observations.

## Evaluate a trace before using it for ranking

The [paired failure benchmark](../../bench/BLOOD.md) holds out entire
revisions. Compare `predict blood fit` on the static columns and on those
same columns plus the previous passing VM observation. Check time order
and inspect the number of truncated histories before interpreting the
result. The recorded reversal experiment found no reliable gain. None
of the unchanged forward tests failed, so their results cannot establish
how often either model catches a real regression.

Check first-place accuracy separately from probability quality. On
[nine later fixes with failures](../../bench/BLOOD.md#ranking-the-first-failure),
matching test text to edited words and literals ranked a failing test first
nine times. Adding trace features yielded eight first hits and lower log
loss. Broad tests can cover many edited branches without exercising the
exact value that triggers a failure. The static fixture verifies that
both candidates receive a score without collecting a VM trace.

The installed fixture changes a copy of the implementation after storing
the passing report. It checks that the proposed edit matches a function
in that trace and calls `predict blood infer` without executing the edited
tests. It also runs the [refit checks](../../bench/test_blood_benchmark.py)
against the frozen dataset. These compare the saved weights, holdout
losses and the first replayed probability for each model.

## Profile when attribution matters

Runtime profiling executes the entry. Use a deterministic workload with a known exit status.
For an entry returning `twice(5)` as its status, add `--allow-exit 10` to runtime profile commands.

| Question | Blood command | Evidence and limits |
| --- | --- | --- |
| Which checks remain? | `blood --json profile --static main` and `blood profile main --prove` | `--prove` counts checks before LLVM. Static disassembly shows residual trap sites, spills, frame and code size. Check objects scanned against total. The sample's 31 objects included runtime code and 213 trap calls with a null runtime summary. These are compiled sites. |
| Where is time spent? | `blood profile main --lines`, `blood profile main --callers twice`, `blood profile main --fn twice --asm` | Compare line samples and caller attribution with generated instructions. `blood profile --profdata merged.profdata` reports execution counts. Preserve target CPU, build flags and symbol identity. |
| What allocates or remains live? | `blood profile main --alloc` and `blood profile main --heap-live` | Separate allocation volume from live memory at exit. For focused tests, measure per-thread `std.perf` heap allocations, bytes and buffer copies after warmup. |
| Did resource use change? | `blood profile main --save base`, then `blood profile main --compare base` | Keep stdout checksum checks enabled. A rise in instructions, allocations or copies can produce exit 2. Inspect the comparison report before interpreting that status. |
| Did a benchmark slow down? | `blood bench --samples 20 --save base`, then `blood bench --samples 20 --compare base` | Use public `bench_*` functions taking `mut b: std.perf.Bencher` and returning `u64`, without type parameters, `needs`, `fails` or `requires`. Interleave revisions on one machine with fixed inputs and warmup. |

`@budget` limits steps, heap allocations and buffer copies. Violations are compile errors in constants and traps in functions.
Put budgets on private test wrappers because instrumentation can inhibit inlining. Measure collection latency and peak memory separately from the workload.

## Preserve the prediction boundary

1. Pin Git revision, compiler, store snapshot, target, test identity and collection time. Blood's `head` is a store identifier. Require agreement with `evaluated` and consistent reports. Collect unversioned maps from the same fixed checkout. Short profile hashes alone cannot establish identity.
2. Before scheduling, use only information available at that decision. Join earlier observations by compatible test and build context. Reserve this run's traces, failures, timings, fuzz results and profile deltas for later decisions. Exclude raw logs, source text, arguments and environment values.
3. Treat missing, refused, ambiguous, stale or partial evidence as unknown. Preserve required checks and dependency order. Fall back to ordinary scheduling when identity or completeness fails.
4. Evaluate each signal family on later changes with full outcomes. Compare time to first new failure, collection overhead and worker time with the same workload and worker count. Report missingness and measured cost alongside any improvement.

For release-specific details, run `blood guide list`, `blood guide testing`, `blood guide perf` and `blood VERB -h`.
The distribution's `share/skill/references/` contains `language.md`, `errors.md` and `traps.md`.
