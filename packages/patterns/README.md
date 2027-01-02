# Smithers patterns in Blood

The `patterns` package builds ordinary `smithers.flow.Flow` graphs. The reference is [`@smthrs/patterns` at ab9230be](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows/patterns). The Blood constructors use the namespace `smithers.patterns` and take the flow name explicitly.

## Run a pattern

A capture step converts a typed failure into an ordinary value. When a check suite, saga or delegation chain captures an action, it rejects retry policies, read-only declarations and idempotency keys before invoking the action. Use the [workflow engine](../flows/README.md#retry-a-typed-infrastructure-failure) directly when the handler needs these guarantees.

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

## Delegation chains

A delegation chain refines one prompt, revises the plan until approval or the round limit, then executes the admitted plan. The host registers every action through `Handlers`. The model can supply goals and optional seat labels. Only the trusted declaration chooses the actual tier actions.

```blood
let tiers = Map.new<str, smithers.flow.Action>()
tiers.insert("weak", smithers.flow.Action.make("quick-answer", "v1"))
tiers.insert("strong", smithers.flow.Action.make("expert-answer", "v1"))
let options = smithers.patterns.DelegationChain {
    tier_order: ["weak", "strong"], max_depth: 3, max_derisk_rounds: 2,
    concurrency: .Some(2), execute: move tiers,
    refine: smithers.flow.Action.make("refine", "v1"),
    plan: smithers.flow.Action.make("plan", "v1"),
    derisk: smithers.flow.Action.make("derisk", "v1"),
    review: smithers.flow.Action.make("review", "v1"),
    settle: smithers.flow.Action.make("settle", "v1"),
}
let chain = options.make("delivery")?
let result = chain.run("request-42", "Review the release")?
```

Run this under the providers in [the executable examples](src/delegation_tests.blood). Check `result.status` first. On completion the final output is the settlement action's result. On a typed failure the result carries the failed step and engine cause. A host error, including interruption or an unknown outcome, propagates without trying another tier.

The two native graphs use the callback payloads of Smithers [DelegationChain.run](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows/patterns/src/DelegationChain.ts). The TypeScript declaration wraps the planning loop in a separate ReviewLoop flow, which uses different revision payloads.

| Stage | Handler input |
| --- | --- |
| refine | `{prompt}` |
| plan | `{goal,round}` from round 1, adding `previous` and `derisk` on revisions |
| derisk | `{goal,plan,round}` |
| chosen tier | `{leaf:{goal,path,seat?},tier,goal,budget?}` |
| leaf review | `{stage:"leaf",leaf,tier,output}` |
| chain review | `{stage:"chain",goal,plan,leaves}` |
| settle | `{prompt,goal,plan,leaves,review,deriskExhausted}` |

For example, `{"sequence":[{"agent":{"goal":"write"}},{"parallel":[{"agent":{"goal":"test"}},{"agent":{"goal":"review","seat":"editor"}}]}]}` requires `max_depth` of at least 3. It limits nesting, container width and total leaves independently. Use `delegation_refusals(plan, max_depth)` for a pure preflight. The execution graph refuses a malformed plan as a unit, returning all diagnostic paths. A sequence waits for the entire earlier subtree. Parallel groups share a concurrency limit across the plan. Ordinal slots can delay a ready sibling until that slot's previous leaf settles. Results always follow plan order.

Derisk and leaf review use `accepted`. Exhausted derisk keeps the last plan. A typed execution failure skips the leaf review, and a rejection advances the ladder. If no tier settles, `leaf_failed` records each tier's error or rejection in order. Tagged PatternError failures from plan, derisk or leaf review preserve the original JSON cause. Keep sensitive inputs out of host errors. The final chain review passes its verdict directly to settle, including a negative verdict.

### Checkpoint and resume

1. Call `chain.planning_flow()?.plan(run_id, payload)?` with a JSON payload such as `{"input":"ship it"}`. The successful final output is a serialized `DelegationHandoff` with the original input, goal and tagged derisk outcome.
2. Store the handoff with its verified declaration and first-round identity. Decode the trusted output as `DelegationHandoff`. Use `chain.execution_flow(handoff)?.plan(next_id, payload)?` with that same serialized handoff as the second payload. The execution round checks it before dispatch. A forged but well-formed handoff cannot authenticate its own provenance.
3. For a durable run, verify and submit each round through the workflow engine. Use `smithers.rounds.execution_id` with ordinal 1 for the second id. [Replay tests](src/delegation_replay_tests.blood) also show store-free JSON plan round trips. The `run` helper keeps no checkpoint and restarting it repeats planning.

The declaration snapshots all tier bindings and exposes `chain.bound()` for the Smithers upper bound on stage calls. The engine's 10,000-node limit budgets eight nodes per planning round and four fixed execution nodes plus `2 + 10 * tiers` per actual leaf. Input, output and worker limits still apply. `DelegationBudget.max_minutes` is forwarded as `maxMinutes` for host enforcement. This adapter accepts replayable, single-attempt actions. The local engine cannot capture exhausted durable retry policies or nested flows as typed tier outcomes, so unsupported policies are rejected before refine. The chain never adds its own retries or launches agents.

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
python3 packages/patterns/test/delegation_reference.py /path/to/smithers > dist/delegation-oracle.ts
bun --no-install --no-env-file dist/delegation-oracle.ts
```

The fixtures exercise 1,738 signal combinations and 56 classification and verdict records. Native tests also verify the graph, chosen calls, compensation order, malformed inputs, implementation drift and JSON plan replay.

[Delegation reference tests](src/delegation_reference_tests.blood) compare 480 ordered validation or leaf traces and 192 bound or refusal records against the pinned TypeScript functions. The scheduler tests use local scripted handlers.
