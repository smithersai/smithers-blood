# Fixed-suite evaluations

`smithers.evals` connects a case executor to [Smithers scorers](../scorers/README.md), compares the results with a version-one baseline, and produces a CI grade and a report. It follows [@smthrs/evals at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/evals). The library declares no host capabilities. The caller provides the task scheduler and each effect implementation.

## Run a local example

From the repository root, run `bash packages/evals/test/example.sh` with Blood 0.0.30. It builds [a separate application](example/main.blood.in) offline in a temporary workspace, checks four process exit codes and removes its workspace. The application has a fixed reference score for a greeting, runs a candidate and prints a one-line grade. Its only inputs are synthetic cases and a choice of demonstration mode.

| Mode | Exit | Meaning |
| --- | ---: | --- |
| `pass` | 0 | A measured candidate met the thresholds and had no outstanding faults. |
| `regress` | 1 | The answer changed and scored worse. |
| `missing` | 5 | The executor failed, leaving the reference score unmatched. |
| Other argument | 2 | The example rejected its arguments. |

## Connect a suite

Add `evals` and `scorers` as local package dependencies. An application providing `std.tasks.PoolTasks` needs `.Scheduler`. Implement the shareable `smithers.evals.CaseExecutor` service. Its `run(item, trial)` receives a validated case and a zero-based trial number. Return an `Executed` with the target declaration ID, target name, JSON output, step key and finite nonnegative latency in milliseconds. Use distinct IDs for different declarations, even when two targets share a name.

The example's `Greeting` layer implements that contract. Its caller uses this pattern inside an error-handling scope.

```blood
let binding = smithers.scorers.Binding { scorer: smithers.scorers.exact()?, applies_to: "greet" }
let suite = smithers.evals.from_json_lines(r#"{"name":"hello","input":"Ada","expected":"Hello, Ada!"}"#,
    smithers.evals.SuiteOptions { name: "greet", concurrency: 1,
        bindings: [smithers.evals.Binding { target_id: 1, binding: move binding }] })?
let run = provide { std.tasks.PoolTasks, Greeting("pass"), smithers.scorers.Redactor.Conservative,
    smithers.scorers.Evaluator.BuiltinsOnly, smithers.evals.ScoreBatch.Inline } {
    smithers.evals.run(suite, smithers.evals.RunOptions { run_id: "example", at: "2026-01-01T00:00:00.000Z" })?
}
let report = smithers.evals.compare(smithers.evals.load(baseline)?, run)?
let verdict = smithers.evals.check(report, smithers.evals.GateOptions { min: .Some(1.0) })?
let grade = smithers.evals.ci_grade(verdict)
```

- `make(options, cases)` and `from_json_lines(text, options)` snapshot the suite. A case's explicit `expected`, including JSON null, overrides the binding's ground truth. Provide a custom `smithers.scorers.Evaluator` to handle custom declarations. Built-ins, context and sampling follow the scorer package. In particular the latency scorer reads its numeric context or `context.latencyMs`.
- Provide the same `run_id`, `sample_id`, canonical UTC millisecond timestamp and stable declaration identities for a retry. The executor and scorer determine whether observed outputs, latencies and reasons are repeatable. Give changed work a new step key and independent repetitions a new sample or run ID.
- Trials run sequentially. Each trial evaluates cases in bounded parallel waves, then dispatches all selected bindings. A passing trial requires at least one observation and every selected score equal to one. Sampling out every binding omits that trial. Unbound cases, inconclusive scores and executor faults count as unsuccessful trials. The first execution and earliest failure survive, even when a later trial completed. Interruption aborts the run. Already admitted work may have completed.
- `summarize` computes pass@1, pass@k (any success), pass^k (all successes) and standard error. Both k estimators sample without replacement. `aggregate` weights cases equally and caps k at each case's observed length.

A target can include a description and an explicit list of capabilities. These describe the evaluation subject and grant no authority. Omitting the fields preserves a name-only target. The [agent suite](../eval-agent/README.md) demonstrates an explicitly empty list. Executor errors include both `_tag` and `name` for compatibility with recorded Effect reports.

## Evidence and retries

`ScoreBatch.Inline` runs built-in or injected scorers without persistence. `ScoreBatch.Recorded` also requires `smithers.scorers.ScoreStore`. A failed write fails the evaluation. A duplicate needs a readable ledger entry with exactly the same recorded observation, including score, reason, metadata and time. A changed score under an old identity therefore cannot overwrite an earlier measurement or count as a successful replay. This compares **redacted observations**. Use the same redaction policy when writing and restoring a checkpoint. The host must bind identities to stable inputs and protect its ledger. The library cannot infer a changed input from equal redacted observations.

A custom `ScoreBatch` must return one result per job identity. Order can change, and several jobs can share a step key and scorer. IDs are the Smithers JSON tuples of suite, run ID, sample, case, step, scorer key and selected ordinal. A multi-trial sample is itself a tuple of sample ID and trial ordinal. Duplicate, missing, unknown, stale or misattributed replies fail the batch. Invalid scores or metadata are inconclusive. A duplicate receipt must include the validating ledger snapshot. `ScoreBatch.Unavailable` explicitly reports unresolved scoring. Service failures and interruptions propagate.

## Baselines and decisions

Use `write(from_run(approved_run)?)?` to serialize an independently reviewed reference run. The host owns storage and promotion. Only measured scores become records, so review case faults and coverage before adopting a baseline. `load` also accepts a legacy v1 artifact without a suite name if its records unambiguously identify one suite. `make_baseline` validates in-memory records. Both comparison and serialization recheck mutable input.

Within each case and scorer, `compare` pairs equal step keys first, sorting duplicate scores in ascending order. It then pairs the remaining records in step and score order. A change at an unchanged step is nondeterminism. A lower score at a changed step is a regression. Either finding fails the gate when the movement exceeds both absolute and relative tolerances. Missing observations name the side that lacks them.

`check` combines findings with requested mean, minimum and per-case thresholds. Always use `ci_grade` for the exit code. A passing numerical gate can still contain unresolved evidence. Exit 1 takes precedence over unresolved observations. Errors, unbound cases, unmatched records and inconclusive observations otherwise produce exit 5. Omitting every threshold still requires a measured score, including when the per-case list is explicitly empty. A zero score alone can pass the default mean of zero. Set a threshold when an absolute quality floor matters.

`report.data()` returns a detached snapshot. Both cases and findings use indices into one ordered observation table. `report_json` sorts keys and limits long strings for presentation. `markdown` escapes table cells and displays six decimal places. Reports may include target outputs and custom diagnostics. Keep sensitive inputs out of IDs and select a host policy appropriate for any report you persist or share.

## Offline experiments

- `optimize(suite, options)` evaluates the initial prompt first. Provide a `PromptExecutor` and `Proposer` alongside the scorer and scheduler. The proposer sees the best and current attempts and the full ordered history. Ties retain the earliest attempt. A target can stop the search early, and `.Fail` makes exhaustion below a target an error. A candidate with no scores or a case failure aborts the search. Search ranks measured scores only. Apply the regular CI gate separately to a winner.
- `backtest(inputs, outcomes, variants)` supplies a `Predictor` with launch-time data and variant settings. It withholds launch keys and outcomes. Duplicate identities fail before prediction. A provider mismatch skips prediction. A typed `PredictionError`, no prediction or an invalid value counts against eligible coverage. Interruptions and host faults abort. Absent or incomplete outcomes are censored, and missing or non-finite actuals are counted separately. The report includes mean absolute error and a confusion matrix for strictly exceeding the budget.

## Boundaries

- This port handles JSON data. JavaScript object graphs, devalue serialization, arbitrary error causes and the order-only scorer protocol are outside its contract. Host implementations own deadlines, cancellation, any I/O and any provider selection. No provider runs by default.
- There are at most 10,000 cases, 1,000 trials per case, 1,024 requested concurrent tasks and 64 active slots per native wave. A run allows 100,000 case × trial × binding combinations, counting an empty binding list as one. Forecast replay allows 100,000 predictions. Standalone trial calculations allow up to one million runs.
- JSON Lines fixtures and baselines allow 8,388,608 and 16,777,216 UTF-16 units respectively. The native canonical JSON limits apply to individual data values. Evidence batches, retained observations and optimization history have separate 32 MiB budgets. An over-budget JSON report fails as a whole. Presentation clips strings at 8,192 UTF-16 units without splitting a Unicode scalar. It preserves prototype-named keys as data.
- Native timestamps start at the Unix epoch. JSON inputs reject duplicate fields and lone surrogates. Step keys must be nonempty. Names and keys reject terminal and direction controls and Unicode line separators. Reconstructed runs receive reference, timestamp, number and disposition checks. Those checks cannot authenticate a host or recover unrecorded cases.
- A recorded job must fit the scorer store's 512-byte identity limit. Use a private ledger, an atomic checkpoint replacement implementation and a stable redactor for durable retries. The in-memory example makes no durability claim.

## Verification

```sh
blood check --all-errors packages/evals/src
blood lint packages/evals/src
blood test --guard --engine native --all-reaching packages/evals/src
blood test --asan --engine native --all-reaching packages/evals/src
bash packages/evals/test/example.sh
```

The native tests run offline. To regenerate the independent reference digests, run the following in a directory where Bun can resolve Effect 4.1.1. Supply the paths to this repository and a local Smithers Git repository containing the pinned revision. The generator reads the selected TypeScript functions with `git show`. It injects only synthetic local fixtures and never installs dependencies.

```sh
bun --no-install --no-env-file -e "$(python3 "$BLOOD_REPO/packages/evals/test/reference.py" "$SMITHERS_REPO")"
```

The oracle covers a three-trial runner with reversed replies, 440 trial summaries, 48 complete baseline/report/grade comparisons, four optimization histories and three backtest variants. An independent subset enumeration checks the estimators even if both implementations were to share a formula error.
