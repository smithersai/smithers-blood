# Durable Markdown and skill dispatch

The optional `core-sqlite` package runs a lowered Markdown or Agent Skills flow through Smithers' native workflow engine. It uses the standard engine database, ownership leases, attempt records and effect journal. The root `core` package keeps its existing capability boundary.

## Try a restart

From the workspace root with Blood 0.0.30 and Python 3, build the [consumer](../example/src/main.blood) and the matching lease helper. Use a new private directory for the database.

```sh
mkdir -p dist
blood pkg fetch
blood build smithers.main -o dist/smithers-blood
blood build durable_markdown.main -o dist/durable-markdown
state=$(mktemp -d)
db="$state/runs.db"
helper="$PWD/dist/smithers-blood"
dist/durable-markdown "$db" "$helper" review review-1 submit 'Review change 42'
printf '%s\n' '"Ready for review"' | dist/durable-markdown "$db" "$helper" review review-1 resume
dist/durable-markdown "$db" "$helper" review review-1 status
dist/durable-markdown "$db" "$helper" review review-1 resume </dev/null
```

Submission returns a pending receipt. The first resume prints `dispatching review` to stderr, reads one UTF-8 JSON string through EOF and returns that string. The second resume returns the same value without reading stdin. Changing the argument under `review-1` fails with `plan_changed`. Replace `review review-1` with `quote quote-1` to exercise a skill. The example accepts responses up to 64 KiB. Missing or malformed responses simulate a lost outcome. No provider, agent, collaborator or skill resource is contacted.

## Resume an approved registry flow

Use the [measured launch path](../README.md#launch-an-approved-registry-entry) when the source comes from a flow or skill catalog. Reconstruct the registration from the same trusted approval and host version in every worker.

```blood
let selected = smithers.markdown.from_registry(source, approved_digest)?
let registration = smithers.markdown.Registration.from_registry(selected, "preview-v1", caller)
let store = smithers.markdown.sqlite(registration, db, "local", helper)?
let receipt = store.submit("review-42", smithers.markdown.Input { args: "topic" })?
let result = store.resume(receipt.run_id)?
```

The [restart test](src/registry_tests.blood) reopens SQLite after submission, rejects a different source with the same visible prompt, and replays a completed result without a second invocation. The caller retains the trusted source and policy outside the run database. Unknown named arguments fail with `invalid_input` before host lookup or submission. A changed binding fails with `plan_changed`. The adapter never fetches a missing source.

## Register a host

The [example manifest](../example/package.blood) grants the adapter filesystem, clock, process and SQLite FFI access. The caller supplies the host, scheduler, randomness and system services shown in the example. The application controls the absolute database path, host ID and matching absolute `smithers-blood` path. Use a trusted directory and executable. Long actions can start the helper with the fixed argument `workflow-pulse` to renew ownership.

```blood
let declaration = smithers.markdown.Registration {
    flow: smithers.markdown.lower_skill("---\nname: quote\ndescription: Quote text\n---\nQuote")?,
    context: smithers.markdown.Context { ceilings: [[]] },
    version: "local-v1",
}
let store = smithers.markdown.sqlite(declaration, db, "local", helper)?
let receipt = store.submit("quote-1", smithers.markdown.Input { args: "雪" })?
let answer = store.resume(receipt.run_id)?
```

A `smithers.markdown.DurableHost` layer implements two operations.

* `version(name)` returns the installed implementation version for a supported action, or `.None`. Keep this lookup free of effects. Change the version whenever behavior changes.
* `invoke(request)` receives an admitted `smithers.markdown.Invocation` for `root.flow`. Return a string on success or raise `HostError` for a known domain failure. Raise `UnknownOutcome {}` when external work might have happened but its result cannot be confirmed.

The trusted application must authorize access to each run. Supply the same locally trusted registration on every restart. The engine key binds the graph, arguments, declaration, caller type, ordered capability ceilings, optional resource directory and implementation version. The adapter rebuilds the invocation from that registration and the saved typed arguments. A model caller is refused when `modelInvocable` is false. Use `request.allows(action, resource)` before protected operations. The host must enforce or refuse budget, deadline, effects, placement and sandbox requirements before doing work. Declared model seats, skills and collaborators grant no authority.

## Recover a run

| Operation | Behavior |
| --- | --- |
| `store.submit(id, input)` | Admit without dispatch. Return a `flows.Receipt` with the run ID, workflow key and current status. Repeated matching submissions are idempotent. |
| `store.observe(id)` | Validate the saved registration and read its receipt without a live host. Return `.None` for an absent ID. |
| `store.run(id, input)` | Submit and drive the same ID. Return a string or the stored typed domain failure. |
| `store.resume(id)` | Drive an existing ID using its saved input. Missing IDs fail with `run_not_found`. |

When a trusted controller records cancellation through `smithers.run_store.RunStore.request_cancel(id)`, call `store.resume(id)` to settle it. A pending or suspended run with no owner or claim closes through the engine's ownership fence. Resume reports `flows.Error { code: "cancelled" }` and observation returns a cancelled receipt. Reopening it reports the same cancellation. This path requires the original trusted registration and saved arguments, but calls neither `DurableHost.version` nor `DurableHost.invoke`. A changed registration or argument still fails with `plan_changed`. A cancellation does not undo external effects or turn a lost reply into a known outcome.

New submissions and `store.run` still check the installed version. An ordinary resume also checks it when the saved row has no cancellation request. If cancellation arrives during version lookup and the lookup fails, retry `store.resume` to observe the request. The engine rechecks the workflow key and request before dispatch.

A known terminal result is replayed without invoking the host. The engine treats the dispatch boundary as irreversible even when the declared task tier is sealed or compensable. The host still receives the declared tier. An unknown outcome fails with `unresolved_attempt` and stays suspended. A process that disappears mid-call can leave a running lease. A second worker without takeover evidence gets `busy`. Reconcile such work with the external system before deciding on any new run. A fresh run ID represents new work.

This adapter handles top-level calls. It does not take over live claims, schedule retries or resolve external outcomes. Arguments, results and domain errors can be persisted. Keep secrets out of them and protect the database and its companion files. The in-memory `Plan.execute` path retains its original replayable contract.

## Verify

```sh
blood test --guard --engine native --all-reaching packages/core/src packages/core/sqlite/src
python3 packages/core/example/check_restart.py
```

The process check uses only temporary state. It verifies that a successful result, a lost reply and termination of its own waiting test worker each leave exactly one action attempt. Remove the temporary directory created in the manual example when finished.
