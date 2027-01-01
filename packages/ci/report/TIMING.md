# Replay timing and recommendations

Read a v1 replay report from standard input. The [Blood command](../src/replay_command.blood) returns JSON by default. Add `--text` to inspect coverage, elapsed time and the recommendation in a terminal.

```sh
smithers-ci replay timing --text < packages/ci/report/test/timing_reuse.json
smithers-ci replay timing < packages/ci/report/test/timing_partial.json
```

The first example clears the 5-second and 10% thresholds on average, with two wins in three commits. In the second, a single replayed job runs faster but the other job is missing. The CLI reports insufficient evidence and withholds the ratio.

Exit 0 means the report was evaluated. Exit 2 means the input was refused or the output could not be written. The command does not execute jobs or change CI settings.

## Blood API

| Question | Blood function | Result |
| --- | --- | --- |
| Which paired measurements were usable? | `observed_timings(report)` | An optional `Sample` over passing pairs, even with partial coverage. |
| Did one pair cover different target counts? | `different_target_counts(pair)` | Compares executed targets plus cache hits on the two sides of one commit. |
| Can the times support a ratio? | `comparison_of(report)` | An optional `Sample` requiring full, comparable coverage. |
| Is it worth trying normal mode alongside CI? | `recommendation_of(report)` | `Advice` with `.Trial`, `.NoChange` or `.InsufficientEvidence`. |
| What can a renderer display? | `timing_of(report)` | `Timing` with the eligible sample, optional headline speed, modes, guidance and limits. |
| How many targets actually ran? | `target_counts(report)` | One line per recorded mode, including failed commits and partial fast runs. |

`snapshot_of(report)` calculates the distribution once for all views. It returns a `Snapshot` with `observed`, `recommendation`, `timing` and `target_counts`. `timing.sample` is the eligible comparison. Use `evaluate(raw)` for an untrusted UTF-8 document. The entire calculation is deterministic and needs zero capabilities. It reads no files, runs no checks and calls no model.

## A portable consumer

Add `Dep { name: "ci.report" }` to a Blood 0.0.30 package. This test uses the wire entry point. The empty report is valid and yields a reason to collect more evidence.

```blood
namespace consumer;

test "a valid empty replay is distinct from an invalid input" {
    let input = r#"{"version":1,"repository":"example/widget","commits":[],"baselineWallMs":0,"normalWallMs":0,"speedup":0,"mismatches":0}"#
    let result = ci.report.timing.evaluate(input)?
    assert result.recommendation.decision is .InsufficientEvidence
    assert result.recommendation.reason == "No commits completed replay."
    assert result.observed.is_none() && result.timing.sample.is_none()
    assert (try ci.report.timing.evaluate("{}")) is .Err(.Invalid)
}
```

For an in-process replay, build typed records directly. Native target reports can omit imported workflow job counts. A three-commit trial still needs all three commits to be distinct.

```blood
namespace consumer;

test "recompute a native target trial from the paired measurements" {
    let commits: Vec<ci.report.timing.ReplayCommit> = []
    for id in ["7bcc931", "603482d", "2ca5b32"] {
        let baseline = ci.report.timing.RunTotals {
            ok: true, wall_ms: 50000.0, work_ms: 120000.0,
            counts: ci.report.timing.StatusCounts { hit: 0, ran: 4, failed: 0, skipped: 0 },
        }
        let normal = ci.report.timing.RunTotals {
            ok: true, wall_ms: 45000.0, work_ms: 60000.0,
            counts: ci.report.timing.StatusCounts { hit: 2, ran: 2, failed: 0, skipped: 0 },
        }
        commits.push(ci.report.timing.ReplayCommit {
            commit: id.clone(), changed_files: 1, baseline, normal, mismatches: [],
        })
    }
    let report = ci.report.timing.ReplayReport {
        version: 1, repository: "example/widget", commits, targets: .Some(["//:unit"]),
        baseline_wall_ms: 150000.0, normal_wall_ms: 135000.0, speedup: 150000.0 / 135000.0, mismatches: 0,
    }
    assert ci.report.timing.valid(report)
    let result = ci.report.timing.snapshot_of(report)
    assert result.recommendation.decision is .Trial
    assert result.recommendation.wall_saved_ms == .Some(5000.0)
    assert result.recommendation.cpu_saved_ms.is_none()
    assert result.timing.modes[1].ratio == .Some(150000.0 / 135000.0)
}
```

## Reading the result

A stop, unreliable result, verdict disagreement or inconsistent speedup count prevents an observed distribution. If both modes failed on the same commit, the observed distribution may cover the other successful pairs. Its independently sorted medians and means use those same passing commits. The wall-time totals use replay order. Without a distribution, saved totals can appear only as raw measurements. Saved comparisons, recommendations and speedups never certify a replay.

For imported workflows, full coverage requires nonzero matching job counts in the report and at every commit. Even matching totals cannot conceal an omitted matrix variant. Each commit must have matching baseline and normal counts of executed targets plus cache hits. For example, 40 runs and 33 hits plus 7 runs agree. Any offsetting difference on another commit cannot repair a gap. The raw observations remain available if both sides passed. A partial job request, omitted commit, unread job, omitted step, runner-only step, skipped check, missing warmup, different tool version or unavailable remote cache withholds the comparison. Explicit cold runs have no requested warmup. The optional `cold` field means a requested warmup could not be performed.

The recommendation also checks retries, an incomplete fast mode, distinct commit IDs, positive durations and complete target results. A trial requires at least 5 seconds **and** 10% saved on average and on a strict majority of commits. Work and CPU savings are separate signed per-commit differences. A single missing CPU value omits the CPU delta. A gain with no cache hits prompts a reversed-order run. When normal mode saves no work, the guidance compares each cache-hit group against its own baselines. These are observations, never proof of causation or permission to drop a required check.

The output uses camelCase JSON. Unavailable `observed` or `timing.sample` is `null`. An unavailable `speed`, `ratio` or savings metric is omitted. Near a tie, the normal mode keeps its numeric ratio but the headline omits a rounded `1.0×` result. A fast total needs both a saved fast measurement and a fast run at every passing commit. The separate target counts still include every recorded fast run.

## Host boundary

A CLI host can read at most `ci.report.timing.max_bytes` (8 MiB), refusing oversized streams and invalid UTF-8 before calling `evaluate(raw)`. The decoder also caps input at 262,144 JSON values and 64 levels of nesting. Return `std.json.encode(result)` on success. Treat `ReportError.Invalid` and `ReportError.ResourceLimit` as input failures. A well-formed report with insufficient measurements is still a successful calculation. The result contains only derived metrics and fixed phrases. Avoid logging the original report, which can contain commands and failure details.

Use `decode_report(raw)` to obtain the typed report itself. Its validation covers the full v1 schema, including historical optional records and signed metrics. The only nullable field is the saved `comparison`, represented by `std.FieldPatch<Sample>` to preserve missing, null and present values. Unknown extension fields are ignored, matching Effect. Ambiguous decoded keys, malformed scalars, excessive nesting and non-finite output sums or ratios fail the host boundary. Typed accessors assume a validated report. Use `valid(report)` for a hand-built value before calling them. The package cannot check that a caller supplied every commit or that measurements are authentic.

The typed helpers preserve JavaScript binary64 addition. The public `evaluate` boundary makes one stricter count check. Each commit's baseline and normal `ran + hit` must fit in a safe integer (at most 9,007,199,254,740,991). Otherwise it returns `.Invalid`. This prevents two distinct target totals such as 2⁵³ and 2⁵³ + 1 from rounding to the same value. The differential comparison exercises the typed upstream behavior and the separate host refusal.

Try the synthetic [reuse fixture](test/timing_reuse.json), which reaches the trial threshold but costs more CPU time, and the [partial workflow](test/timing_partial.json), which has one measured passing pair and no eligible speedup.

## Verification

From the workspace root, run the portable tests and compile both examples independently. Use an AddressSanitizer-capable compiler.

```sh
blood --frozen check --all-errors packages/ci/report/src/timing*.blood
blood --frozen lint packages/ci/report/src/timing*.blood
blood --frozen test --guard --engine native packages/ci/report/src/timing*.blood
blood --frozen test --asan --engine native packages/ci/report/src/timing*.blood
python3 packages/ci/report/test/timing_reference.py --consumer
```

The optional offline comparison needs a local Smithers checkout containing `fa42f71a4e2a2c9ae5f4109a9b75b0f09587db9c`, Bun 1.4.5 and a preinstalled Effect 4.1.1. No installation runs. The comparison reads only pinned files by Git object name, checks the source hashes and stages the original pure schema and timing functions in a temporary directory. It compares full decoded reports, measurements, ratios, advice, target counts and exact guidance text against an independent Blood consumer. The TypeScript and test-only stdio bridge are absent from the production package.

```sh
python3 packages/ci/report/test/timing_reference.py "$SMITHERS" "$NODE_MODULES"
```
