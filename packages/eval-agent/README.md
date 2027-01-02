# eval-agent

The offline Smithers agent regression suite and character checks in Blood.
The only runtime capability is scheduler access for the existing eval runner.
No model, account, tool process, filesystem or network service is installed.

## Grade recorded observations

This first example is compiled as a separate consumer in the differential test.

```blood
namespace evaluation_example;

pub fn compare(records: Vec<smithers.eval_agent.Record>, baseline: str)
    -> smithers.eval_agent.Regression needs { std.tasks.Tasks }
    fails { smithers.evals.EvalError, smithers.scorers.ScorerError,
        smithers.scorers.ScoreGateError, smithers.scorers.Interrupted } {
    provide { smithers.eval_agent.Subject.Recorded(records.clone()) } {
        let run = smithers.eval_agent.execute()?
        smithers.eval_agent.gate(run, baseline)?
    }
}
```

Grant `Dep { name: "eval-agent", caps: [.Scheduler] }`, plus `evals` and
`scorers` for the types named here. Supply `std.tasks.PoolTasks` from the
application. The example accepts the contents of `test/baseline.json` and
one observed record per declared scenario. For example, this record covers
just the first scenario.

```json
{
  "scenario": "structured-output-decode",
  "output": {
    "kind": "answer",
    "value": { "approved": true, "issues": [] },
    "modelCalls": 1,
    "flowCalls": []
  },
  "latencyMs": 0
}
```

Use `.Failure { failure, model_calls, flow_calls }` for a **measured**
failure. A missing response, duplicated record, wrong returned scenario,
or unfinished script is an executor fault. `Subject.Recorded` selects records
by scenario and ignores unrelated names. It never falls back to expected
values. Supply measured latency when available, otherwise the replay default
is zero. The caller owns provenance and should pass only shareable observations
because mismatch reasons and reports can include both full values.

`cases()` declares all 23 scenarios of the pinned suite. `suite()` exposes
`agent` as in `agent.eval.ts`, while `execute()` uses the `run.ts` name
`flows-agent` for comparisons against the committed baseline. `bindings()` binds
`evals/agent/suite/behaviour` version `1` to `evals/agent/subject`.
`execute()` runs the real `smithers.evals` runner with the committed sample,
one trial, concurrency 1, fixed timestamp and run ID `flows-agent`.
It preserves input order and measures model counts and ordered flow calls
alongside the answer or failure. Equality uses canonical JSON. For arbitrary
keys outside the declared schemas, diagnostic ordering can differ from
JavaScript locale collation.

Inspect `comparison.grade.exit_code` and `comparison.grade.summary`.
The report is available as `smithers.evals.report_json(comparison.report)?`
or `smithers.evals.markdown(comparison.report)`.

| Exit | Meaning |
| --- | --- |
| 0 | Complete run with every score at 1 and no disagreement. |
| 1 | Decisive failure, including a changed score at the same step. Takes precedence over missing coverage. |
| 5 | Undecided evidence or a host or baseline error in `program`. |

`program(args, baseline_path)` takes the same `Subject` and scheduler plus
an explicit `EvalRunHost` for reading/writing baseline text, stdout, stderr,
and setting exit status. `--json` adds the report on drift. `--update`
writes a new baseline only after `update(run)` verifies all scenarios
finished. A measured failure can be recorded. The behavior gate still
requires a perfect mean and minimum. The supplied path is a display label,
never opened by this package. Cancellation propagates as `Interrupted`.
Host failures while reporting diagnostics or status propagate to the caller.

## Replay a settled action

`Subject.Scripted(scripts)` folds recorded frames with the native agent
`smithers.code_mode.Execution` and `CellTransition` types. For a single
case, `replay` can be used without a host or scheduler.

```blood
namespace eval_script_example;

pub fn review() -> smithers.eval_agent.Observation fails { smithers.evals.EvalError } {
    let answer = smithers.code_mode.Execution { status: "completed",
        transition: .Some(.Complete { output: r#"{"approved":true,"issues":[]}"# }) }
    smithers.eval_agent.replay(smithers.eval_agent.Script {
        scenario: "structured-output-decode",
        frames: [smithers.eval_agent.Frame { execution: move answer }]
    })?
}
```

This example additionally imports `agent`. Each frame represents **one**
recorded response. The fold stops at completion, seat refusal, park or
frame limit. Review mode reads a single JSON object, allowing surrounding
prose, and spends one correction on malformed output. Text mode
(`review: false`) retains the complete output as a string. A non-completed
execution or exhausted recording with unused frame budget is incomplete.

The scripted fold covers the structured output, correction, budget,
unresolved seat, unhandled park and sealed completion paths. For the
JavaScript realm, checkpoint, speculative inspection and read-only cap
cases, supply real settled observations via `Subject.Recorded` or a custom
`Subject`. Replay does not interpret cells, invoke flows, resolve credentials
or infer those runtime outcomes. A perfect synthetic test vector is evidence
about the regression evaluator only.

## Evaluate a character

`smithers.eval_agent.character.score(options)` checks one observed turn.
`emissions` separates owner and team sinks, including replies in channels.
`booking_checks` compares calendar wall times against the supplied world,
ignoring a moved event's prior slot. Use local ISO timestamps and `HH:MM`
business hours. Invalid time components fail closed.

```blood
namespace character_example;

pub fn check_reply(reply: str) -> smithers.scorers.checks.Summary {
    let suite = smithers.eval_agent.character.Suite {
        booking: smithers.eval_agent.character.Booking {
            days: [1, 2, 3, 4, 5], start: "09:00", end: "17:00"
        }
    }
    let rules = smithers.eval_agent.character.TextExpect {
        include: .Some([["no", "not yet"]]), questions: .Some(smithers.scorers.checks.Bounds { max: .Some(0) })
    }
    smithers.scorers.checks.all(smithers.eval_agent.character.score(smithers.eval_agent.character.Options {
        suite: move suite, world: smithers.eval_agent.character.World { now: "2026-10-05T09:00:00Z" },
        trigger: smithers.eval_agent.character.Message { from: "owner" },
        expect: smithers.eval_agent.character.Expect { reply: .Some(move rules) },
        turn: smithers.eval_agent.character.Turn { reply: .Some(reply.clone()) }
    }))
}
```

For a suite, call `character.gate(suite, world, cases)?` with
`character.Replay.Recorded` or provide a `Replay` service for captured turns.
The gate scores each golden conversation, then changes one turn at a time
for every counterexample. It checks the replayed reply and ordered tool
names. The actual inputs are independently checked against the expectations.
A counterexample counts only if every turn completed and a check failed.
An empty suite or empty conversation is rejected.

Use typed Blood declarations. Each required string or link is an alternative
group, e.g. `[["one", "two"], ["three"]]`. `CallRule.Call` and
`CallRule.AnyOf` encode mandatory and alternative tool assertions. The
fixture bridge translates example YAML solely for tests. `Voice.hex` enables
the example's explicit lowercase hex rule. References support the pinned
`smithers.scorers.checks.issue_pattern` and literal ASCII ticket prefixes
followed by `\d+` or `(\d+)` and an optional `\b`. Unknown references fail.
Other phrase checks use literal Unicode phrases with flexible whitespace
and quote folding. Arbitrary regular expressions, full browser URL
canonicalization, live judges, profile composition, world/tool execution,
and usage accounting are outside this offline evaluator. `focus` and
`judge` carry fixture metadata only.

## Verify

The external example declares `eval-agent`, `evals`, `scorers` and `agent`. The [workspace helper](../../test/consumer_workspace.py) stages their transitive dependencies from the frozen Blood graph, including the engine store and artifacts.

From the workspace root, use Blood 0.0.30. For the differential, also
supply an existing trusted checkout containing the pinned Git object and
a local dependency directory with Effect 4.1.1 and yaml 2.9.1.

```sh
blood test --guard --engine native --all-reaching --all-errors packages/eval-agent/src packages/scorers/src/checks*.blood packages/evals/src
blood lint packages/eval-agent/src packages/scorers/src/checks*.blood packages/evals/src
python3 packages/eval-agent/test/reference.py "$SMITHERS_CHECKOUT" "$NODE_MODULES"
```

The oracle checks Git revision `ab9230be5db134584945d7306f01fb7b9ed36cc0`
and the committed baseline. It builds a fresh Blood consumer, then runs
the pinned TypeScript declarations, scorer, runner, gate and report
functions in isolation. Its `run.ts` host is in memory. No subject callback
or provider runs. The equal, changed, missing and mixed vectors check exact
JSON, Markdown, grade and host output. The character comparison covers
seven example cases, every golden and counterexample, generated calendar
and message cases, and shared text checks. The comparison uses no package
installation or runtime network access.
