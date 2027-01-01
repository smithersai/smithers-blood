# Smithers patterns in Blood

The `patterns` package builds ordinary `smithers.flow.Flow` graphs. The reference is [`@smthrs/patterns` at ab9230be](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows/patterns). The Blood constructors use the namespace `smithers.patterns` and take the flow name explicitly.

## Run a pattern

[The consumer test](src/consumer_tests.blood) defines an inventory handler in a separate namespace. It reserves a seat, handles a declined payment, releases the seat and calls a second flow to find a route. Run it with the rest of the package from the workspace root.

```sh
blood test --guard --engine native --all-reaching packages/patterns/src
blood lint packages/patterns/src
```

Use dependencies `patterns`, `flow`, `engine` and `keys` for the examples. Local execution needs scheduler and random capabilities. In tests, the fixed random provider makes replay comparisons deterministic.

```blood
let saga = smithers.patterns.Saga { steps: [
    smithers.patterns.SagaStep { id: "seat", action: smithers.flow.Action.make("reserve", "v1"),
        compensation: smithers.flow.Action.make("cancel", "v1") },
    smithers.patterns.SagaStep { id: "ticket", action: smithers.flow.Action.make("charge", "v1"),
        compensation: smithers.flow.Action.make("cancel", "v1") },
] }
let flow = saga.make("booking")?
provide { Inventory, smithers.patterns.Runtime, smithers.keys.Digest.Native, std.sys.Random.Fixed, std.tasks.PoolTasks } {
    let plan = flow.plan("booking-1", r#"{"input":"train"}"#)?
    let saved = std.json.encode(plan)
    let result = std.json.decode<smithers.flow.Plan>(saved)?.execute()?
    assert result.status == "completed"
    assert result.outputs[result.outputs.len() - 1].value == r#"{"_tag":"Compensated","failure":{"_tag":"Declined"}}"#
}
```

Implement `smithers.patterns.Handlers` alongside `smithers.patterns.Runtime` for Saga, CheckSuite and Escalation.

- `describe(name)` returns the registered `smithers.workflow.ActionDeclaration` or `.None`. The engine checks the entire plan, including inactive arms, before execution. Keep registrations stable throughout a run.
- `invoke(name, call)` dispatches on the **member name**. The original `smithers.workflow.Call` carries its step, attempt, input, dependencies and cancellation state. Its `action` can be an internal wrapper name. The `flows/patterns/` prefix is reserved.
- Return `.Succeeded { value }` or `.Failed { error }` with an encoded JSON value. Only typed failures can be caught. Raise `smithers.workflow.WorkflowError` for host failure or an unknown outcome. This stops the run without guessing what happened.
- The engine stores intermediate inputs and outputs as ordinary workflow data. Keep credentials outside those values. Treat serialized plans as trusted application artifacts.

`plan.execute()` performs a fresh store-free execution and will invoke members again on replay. It checks the planned identity against live implementations. Persistent hosts can use the normal verified `plan.submission` and the same actions provider with the Smithers workflow engine. Local replay alone provides no deduplication of external work.

## Saga

`Saga.make(name)` requires a nonempty list of unique step ids. A forward action receives `{input, completed}`. Only successful earlier steps appear in `completed`. Each compensation receives `{id, input, value}` and runs in reverse completion order.

| `on_failure` | Result after a typed failure |
| --- | --- |
| `.Compensate` (default) | Unwind, then return `{_tag:"Compensated", failure}`. |
| `.CompensateAndFail` | Unwind, then re-raise the original error. |
| `.Fail` | Stop immediately. The graph contains no compensation calls. |

Success yields `{_tag:"Completed", values}`. A failed compensation leaves residue and the remaining compensations still run. The final `compensation_failed` pattern error includes `cause.failure` and every `{id,error}` in `cause.residue`. Blood uses deterministic string order for diagnostics. Smithers uses the host locale's `localeCompare`, which can order mixed-case or non-ASCII ids differently.

## Check suites

```blood
let lint = smithers.patterns.Check {
    id: "lint", member: .Action { action: smithers.flow.Action.make("lint", "v1") },
}
let tests = smithers.patterns.Check {
    id: "tests", member: .Action { action: smithers.flow.Action.make("tests", "v1") },
}
let suite = smithers.patterns.CheckSuite {
    checks: [lint, tests], strategy: .AllPass, concurrency: 2, continue_on_fail: true,
}
let flow = suite.make("checks")?
```

Each check receives `{check, input}`. Declared keys follow JavaScript object enumeration order. The verdict has `passed`, `failed`, `errors`, `strategy` and `verdict` fields. Use `.AllPass`, `.AnyPass` or `.Majority` (strictly more than half). A typed failure propagates unless `continue_on_fail` is true. A tolerant batch retains the exact error, including `null` and `false`.

```blood
let payload = r#"{"checks":["10","2","__proto__"],"input":"revision"}"#
let ids = std.json.Value.parse(payload)?.get("checks")?
let options = smithers.patterns.Discovered {
    check: .Action { action: smithers.flow.Action.make("inspect", "v1") },
    strategy: .Majority, concurrency: 2, on_empty: .Fail,
}
let flow = smithers.patterns.make_discovered(options, "discovered", ids)?
let result = flow.execute("scan-1", payload)?
```

Build a discovered graph from the actual payload's `checks` array. The graph preserves list order and checks the array again before dispatch. A different valid array raises `PlanChanged`. Non-string, duplicate and empty ids produce a typed `invalid_input` failure. An empty list follows `.Pass` or `.Fail` without invoking a member.

Pure helpers include `passed`, `classify`, `rows`, `verdict`, `discovered_ids` and `empty_verdict`. A plain scalar `false` passes, while a row with `ok:false`, `passed:false`, `failed:true` or a meaningful error fails. Use `rows(values, ids, true)` only for quarantined envelopes.

## Escalation

```blood
let ladder = smithers.patterns.Escalation { rungs: [
    smithers.patterns.Rung { flow: .Action { action: smithers.flow.Action.make("quick", "v1") } },
    smithers.patterns.Rung { flow: .Action { action: smithers.flow.Action.make("expert", "v1") } },
] }
let flow = ladder.make("route")?
```

Rungs receive `{input}`. An optional per-rung `escalate_if` receives `{result, level}` and only literal `false` settles. Otherwise the shared `accept` receives `{result}` and uses `accepted` (`true`, `"approved"`, `{approved:true}` or `{accepted:true}`). With neither predicate, `default_escalate` escalates null, meaningful errors, `failed:true` and `ok:false`.

The result is `{level,result,exhausted:false}` on settlement. The optional fallback runs once with the original input at level `rungs.len()`. Without a fallback, exhaustion retains the final result and adds `accepted:false, exhausted:true`. A typed member failure propagates.

## Native boundaries

- The existing `Bounded`, `MapReduce`, `Panel` and `Runbook` constructors continue to work with ordinary workflow actions. See [their tests](src/patterns_tests.blood).
- Saga and tolerant checks catch registered actions. Caught actions must be replayable, single-attempt, and have no external effect kind or imported contract digest. Strict checks and escalation also accept inline flows. An inline flow placed under another guard must have no existing guards, as each native step supports one condition.
- Check batches have at most 256 members. A positive safe integer concurrency is capped at 64 native workers. Batch barriers make the order of later starts deterministic.
- Planning, input and result budgets come from the existing engine. No live model, command runner or retry policy is installed here.

## Reference comparison

With a local checkout containing the pinned Smithers commit, regenerate both digests in [the reference tests](src/reference_tests.blood). The test helper extracts only the pure functions from the specified revision. Running a Blood pattern has no TypeScript dependency.

```sh
mkdir -p dist
python3 packages/patterns/test/reference.py /path/to/smithers > dist/patterns-oracle.ts
bun --no-install --no-env-file dist/patterns-oracle.ts
```

The fixtures exercise 1,738 signal combinations and 56 classification and verdict records. Native tests also verify the graph, chosen calls, compensation order, malformed inputs, implementation drift and JSON plan replay.
