# Flows

Use one direct dependency to declare a Blood workflow, inspect its plan and run it with application code. The [hello-flow application](../../examples/hello-flow) contains the full example, including its [package](../../examples/hello-flow/package.blood), [host](../../examples/hello-flow/src/main.blood) and [tests](../../examples/hello-flow/src/main_tests.blood).

## Run the example

From the workspace root with Blood 0.0.30 installed, run

```sh
blood build hello_flow.main -o ./hello-flow
./hello-flow Ada
blood test examples/hello-flow/src/main_tests.blood --engine native
```

The application writes `Hello, Ada!` to stdout and `running greet` to stderr. Pass an empty argument with `./hello-flow ''` to see a failed run. The exit code is 1 and the failure identifies step `greet` with cause `name required`. Planning and I/O errors exit with code 2.

## Declare a workflow

Add `Dep { name: "flows" }` to a workspace package. The example grants its own executable environment access for arguments, stdio for messages, randomness for engine validation and a scheduler for the task pool. The workflow library grants itself no host capabilities.

```blood
@derive(std.Json)
pub struct Request { pub name: str }

pub fn greeting() -> flows.Flow fails { flows.Error } {
    let request = flows.Node.input("request")
    let name = request.planned().get("name")
    let greet = flows.Action.make("hello", "v1").call("greet", flows.Input.from(name))
    flows.Flow.make("greeting", [move request, move greet])?
}
```

The payload is a Blood value implementing `std.Json`. Pass a struct for a JSON object. A string is encoded as a JSON string. A planned field selects a value at execution time and adds the dependency automatically. `Input.bind` fills a null leaf, `Flow.call` inlines a workflow under a new step name, and `Node.all` returns its children’s outputs by name. Use `Flow.set_concurrency` to set a limit from 1 through 64.

## Supply a host

Implement a `flows.Interpreter` layer whose `version` returns the installed version for each action and `.None` for unknown names. Keep this lookup free of side effects. Its `invoke` receives a `flows.Call` with the resolved input, dependencies, run ID, step name and attempt. Decode the input using `call.decode<T>()?` and return `flows.Outcome.succeed(value)` or `flows.Outcome.fail_with(error)`. The [example host](../../examples/hello-flow/src/main.blood) injects stdio and handles malformed input.

```blood
let request = Request { name: "Ada" }
let runtime = flows.Runtime.make([greeting()?])?
let plan = runtime.plan("greeting", "run-1", request)?
let run = provide { std.tasks.PoolTasks, flows.Interpreter.Greetings } { plan.execute()? }
```

Each runtime owns its registry and rejects duplicate names. Planning checks the graph without calling the interpreter. `plan.key()` covers the workflow definition, action declarations and canonical payload. `plan.json()` includes the run-specific identities. Before executing any step the engine verifies the plan against the live action versions. A missing implementation or changed version raises `flows.Error`. A domain failure returns a run with `status() == "failed"`, `failed_step()` and `cause_json()`. Read a successful result with `run.value<str>("greet")?`. `runtime.execute` combines planning and execution.

The local `execute` methods run replayable actions once and reject explicit or implicit retry plans before starting any handler. Use `execute_with_retries` to opt into the clock and policy below. Both local paths start fresh, even with the same run ID. Neither needs a database, Bun executable or process grant. The SQLite adapter preserves progress across invocations. Use `plan.submission_json()` for a custom engine host. Treat payloads and outputs as application data.

## Choose between two paths

`flows.Node.branch(subject, expected, yes, no, join)?` compares the subject's result to a typed literal using canonical JSON equality. The [greeting example](example/src/branch.blood) chooses between two inline calls after a language signal. A simpler version can branch directly on the input.

```blood
let language = flows.Node.input("language")
let french = flows.Node.succeed("fr", flows.Input.literal("Bonjour"))
let english = flows.Node.succeed("en", flows.Input.literal("Hello"))
let join = flows.Action.make("greeting", "v1").call("message", flows.Input.literal(false))
let choice = flows.Node.branch(language, "fr", french, english, join)?
let flow = flows.Flow.make("welcome", [move choice])?
```

The `greeting` handler in the example reads `call.dependencies`. With the join above, a French selection supplies one output with ID `fr` and JSON value `"Bonjour"`. The handler returns a typed `Greeting`. Read it with `run.value<Greeting>("message")?` or use `choice.planned()` to wire a continuation before building the flow.

- The plan includes the subject, both arms and a single-step join. Give each step a distinct ID. `Flow.call` scopes the steps of an inline arm. An arm with an existing guard or a multi-step join raises `invalid_definition`.
- Use a join with literal input and no extra dependencies to receive just the selected arm. If the subject is skipped, both arms and this join are skipped. A selected failure fails the run. Extra dependencies also reach the join, and a binding to a skipped result skips the join.
- Both arms must pass version and execution checks, including the unselected arm. Any wait requires a durable host. A skipped arm creates no action attempts. Resume validates the saved graph, including the comparison. Continuing execution requires the original versions of both arms.
- This operator uses the Blood engine's equality guard and an explicit join. It accepts no predicate callback and creates no child runs. Use replayable actions throughout.

## Retry a replayable action

The [lookup example](example/src/retry.blood) simulates a busy service. The interpreter returns a typed error on attempts one and two and succeeds on the third. It never makes a network request.

```blood
let policy = flows.RetryPolicy {
    initial_ms: 10.0, factor: 2.0, max_ms: 100.0,
    max_attempts: .Some(3), expiration_ms: .Some(100.0),
    retryable: .Some([flows.Retryable { tag: "Busy", code: .Some("429") }]),
}
let lookup = flows.Action.make("fetch", "v1").with_retry(policy)?
let source = flows.Node.input("source")
let data = lookup.call("data", flows.Input.from(source.planned()))
let read = flows.Flow.make("read", [move source, move data])?
let plan = read.plan("retry-1", "雪")?
provide { Lookup, std.tasks.PoolTasks, std.sys.Clock.Test } {
    let run = plan.execute_with_retries()?
    assert run.value<str>("data")? == "loaded 雪"
    assert std.sys.Clock.now() == 33000000
}
```

The example’s enclosing host supplies randomness for planning and stdio for the trace. In production, supply a real monotonic clock with `std.sys.Clock.Live`. The same opt-in method is available on `Flow` and `Runtime`. Use only idempotent actions. Both local paths reject irreversible steps, waits and human tasks during preflight.

- `Action.with_retry` validates and copies a policy. Each call of the returned action embeds that policy in the workflow key. Without a policy or repeat evidence, a typed failure ends the call. Attempts start at one and reuse the resolved input and dependencies.
- `max_attempts` includes the first invocation. `expiration_ms` limits the start of another attempt, measured from the first start. It cannot interrupt an already running handler. Set either bound or both. The Smithers default `RetryPolicy {}` starts at 200 ms with factor 1.5 and a 30 s delay cap, with no count or lifetime bound. `RetryPolicy.transient()` starts at 5 s, doubles up to 5 min and expires after 2 h.
- Return `Outcome.fail_with(error)` for a known failure. The engine matches the JSON `_tag` or fallback `name` with an optional exact string `code`. Omitting `retryable` allows all failures except denied tags. An empty list allows none. `non_retryable` and the built-in corruption and quarantine exclusions take priority. The last failure survives in `cause_json()`.
- The example’s first failure asks for `retryAfterMillis: 13`, raising 10 ms to 13 ms. The next delay is 20 ms. Hints respect the delay cap and expiration. `policy.next_delay(attempt)?` previews the backoff. `policy.decide(attempt, error)?` also applies tags, codes and hints. Pass optional elapsed milliseconds and a sample in [0, 1] for deterministic previews. Execution derives jitter from the step identity and attempt.
- Both hosts round waits up to whole milliseconds. A zero jitter draw can retry immediately with a count limit. Without that limit it requires one millisecond of progress. A frozen or regressing clock during a wait raises `clock_unavailable`, as does a wake time beyond the clock’s range. A local wait checks cancellation in intervals of at most 100 ms.
- If the outcome is unknown, return `Outcome.unresolved()`. This stops the drive with `unresolved_attempt` and spends no additional attempt. A later explicit durable resume can invoke the interrupted replayable action again under the same attempt number. Keep irreversible operations outside this interpreter.

### Retry a typed infrastructure failure

For a lookup that writes nothing, declare `read_only()`. For an operation that really deduplicates repeated requests, supply a stable key. Each method returns a new action.

```blood
let lookup = flows.Action.make("lookup", "v1").read_only()
let start = flows.Action.make("start", "v1").with_idempotency_key("job-42")?
let job = start.call("job", flows.Input.literal("job-42"))
let check = lookup.call("status", flows.Input.from(job.planned()))
let flow = flows.Flow.make("jobs", [move job, move check])?
```

Use the SQLite host or `execute_with_retries`. The handler receives the same `call.idempotency_key` on every keyed attempt and must enforce it wherever it writes. Use a separate key for each logical operation. The string is stored in the plan and must be nonempty, without NUL, at most 1,024 UTF-16 code units. Keep sensitive data out of keys. A run ID or flow execution key alone grants no action retries.

When no policy was declared, the engine retries only known infrastructure failures, starting at 5 seconds, doubling to 5 minutes and stopping after 2 hours. For example, `Outcome.fail_with` carrying `{"_tag":"@smthrs/kernel/Unreachable"}` can retry. An unregistered error, ordinary text such as `EAI_AGAIN`, or a later business failure stops the retry. The innermost registered tag in up to 16 cause objects wins. This subset implements the pinned core fault table, including code checks for cancellation and sandbox provider errors. It has no global extension registry. A declared `with_retry` policy always takes precedence, including when it rejects a failure.

With SQLite and `set_concurrency(2)`, two independent fresh lookups can start together. Both outcomes are recorded before either step sleeps. The [concurrency test](example/src/implicit_wave_tests.blood) checks that a peer finishes at 0 ms even when a keyed write retries at 5,000 ms. Retry waits run in declaration order.

On restart, if every step in the batch has a settled attempt, the engine reuses the latest surviving result for each step. Successful outputs remain available even after a sibling fails. Only failed implicit attempts go through retry classification again. If a prior implicit batch has missing or running attempts, the engine resumes sequentially and stops at the first terminal failure. The [restart tests](example/src/implicit_wave_replay_tests.blood) cover both paths, including a clock correction during backoff. Explicit retry policies and conditional branches continue to use the sequential dispatcher.

The [SQLite consumer tests](example/src/infrastructure_tests.blood) cover both eligible forms, key drift, cancellation and expiry. The adapter accepts these declarations for its replayable handlers. A custom engine host must explicitly set `ActionDeclaration.accepts_repeat_evidence = .Some(true)` for a compatible replayable handler. The engine rejects such declarations on irreversible, imported or system steps. It does not wrap arbitrary effects with `Action.retry` or turn unknown outcomes into typed failures.

The [reference comparison](test/retry_reference.ts) uses the original Smithers source at `ab9230be5` with dependencies installed. It checks the source hashes, nine invalid policies and one-based attempts. The [native fixture](src/retry_reference_tests.blood) independently checks the same 5,760 generated delay and decision pairs, including exact expiration boundaries and full jitter.

```sh
bun --no-install --no-env-file packages/flows/test/retry_reference.ts "$SMITHERS/packages/smithers/flows/flow"
bun --no-install --no-env-file packages/flows/test/infrastructure_reference.ts "$SMITHERS/packages/smithers/flows/flow"
blood test --guard --engine native packages/flows/src/retry_reference_tests.blood
blood test --guard --engine native packages/engine/src/infrastructure_tests.blood packages/flow/src/infrastructure_tests.blood packages/flows/example/src/infrastructure_tests.blood
```

## Durable execution with SQLite

The [letter application](example/src/main.blood) writes a draft, waits for an approval and formats the approved text. It sends no messages. Each command below starts a new process against the same database. Run these commands at the workspace root with Blood 0.0.30.

```sh
mkdir -p dist
blood build smithers.main -o dist/smithers-blood
blood build durable_flow.main -o dist/durable-flow
state=$(mktemp -d)
db="$state/letters.db"
helper="$PWD/dist/smithers-blood"
dist/durable-flow "$db" "$helper" submit Ada
dist/durable-flow "$db" "$helper" resume
dist/durable-flow "$db" "$helper" status
dist/durable-flow "$db" "$helper" approve
dist/durable-flow "$db" "$helper" resume
dist/durable-flow "$db" "$helper" resume
```

The first resume prints `running draft` on stderr and returns a suspended run. Approval delivers a single signal. The next resume prints `running publish` and returns `Approved: Hello, Ada!` in the `publish` output. The last resume returns the saved result with no action logs. Try `submit Grace` against the same database to see `plan_changed`. The example always uses `letter-1` for its run ID.

### Wire a host

The [consumer manifest](example/package.blood) opts into `flows-sqlite` with filesystem, clock, process and FFI grants. The executable also depends directly on `database` to supply `smithers.sqlite.Native`. Its `main` provides `std.Unsafe`, the SQLite service, filesystem, clock, task pool and its own `Letters` interpreter. The standard host supplies randomness and process access. The local `flows` package still declares no host capabilities.

```blood
let runtime = flows.Runtime.make([letter()?])?
let host = flows.sqlite(runtime, path, "worker-a", lease_executable)?
let request = Request { recipient: "Ada" }
let plan = runtime.plan("letter", "letter-1", request)?
let receipt = host.submit(plan)?
let parked = host.resume(receipt.run_id)?
assert parked.status() == "suspended"
assert host.signal(receipt.run_id, "review", true)? == .Completed
let result = host.resume(receipt.run_id)?
let message = result.value<str>("publish")?
```

Choose an absolute database path in an existing, trusted directory and a stable host ID unique to one PID namespace. `flows.sqlite` resolves the parent directory, creates or migrates the engine database and refuses a symlink at the database file. Pass an absolute path to a trusted matching `smithers-blood` executable. The workflow engine runs in process. During long actions its lease service can launch the supplied executable with the fixed `workflow-pulse` argument to renew ownership. Keep this path under application control. Never derive it from a workflow payload.

### Choose an operation

| Call | Behavior |
| --- | --- |
| `host.submit(plan)` | Checks the registered graph and current action versions. Persists a pending submission without invoking actions. Returns a receipt with `run_id`, `workflow_key` and `status`. |
| `host.start(name, payload)` | Submits a fresh UUID for each call. |
| `host.ensure(name, key, payload)` | Uses the same flow-scoped execution ID as Smithers `Flow.ensure`. Preview it with `runtime.keyed_plan(name, key, payload)?.run_id()`. Reusing a key with different input fails. |
| `host.run(plan)` | Admits and drives the plan until it suspends or finishes. |
| `host.drive(plan, hold_ms)` | Drives work that is due, waits for short deadlines and reports what to schedule next. |
| `host.next_wake(id)` | Reads the next wake time, if any, in Unix milliseconds. |
| `host.observe(id)` | Reads status, timestamps and any final result from one snapshot without an interpreter. Returns `.None` for an unknown ID. |
| `host.poll(name, id)` | Reads the named execution's result without driving it. |
| `host.interrupt(name, id)` | Requests durable cancellation and returns an `InterruptOutcome`. |
| `host.signal(id, name, value)` | Completes the matching active `Node.wait_for`. A second delivery at the same wait returns `.Existing` and preserves the first value. Wrong or inactive waits return `.NotWaiting`. |
| `host.resume(id)` | Reopens the stored input and uses the registered workflow. Restores settled attempts and returns the stored result for a finished run. A missing ID fails with `run_not_found`. |
| `host.recover_local(id)` | Attempts to take over a stale, running, top-level workflow after its local worker has exited. |

For a suspended run, `waiting_token()` identifies an event wait and `wake_at()` gives the epoch millisecond deadline for `Node.sleep`. The caller schedules the next resume after delivering a signal or reaching a deadline. A suspended observation has no final result. To continue execution in another application process, register the same workflow and versions, open the same database and call `resume` with the original ID.

This adapter drives top-level, replayable workflows. The engine can repeat an interrupted action, so use idempotent handlers and change the declared version when semantics change. The host creates a fresh owner nonce for every drive. Ordinary `run` and `resume` calls supply no takeover evidence. They return `busy` when another worker owns the run, even if its heartbeat is old. A domain failure is a saved failed `Run`. Authorization, identity and storage errors remain failures of the operation.

For hosts with their own stores, `Runtime.submit`, `Runtime.drive`, `Runtime.observe`, `Runtime.poll`, `Runtime.interrupt` and `Runtime.signal` take explicit engine services. The [SQLite adapter](sqlite/src/durable.blood) shows the complete wiring.

### Drive a hosted execution

Use `host.drive(plan)?` to run a workflow from a job queue or alarm. Each call verifies the original input and registered action versions, then lets the ordinary engine claim any due work. An early call on a parked run reads the schedule without acquiring the lease. Duplicate calls return the saved status after settlement.

| `flows.Driven` | Host action |
| --- | --- |
| `.Settled { status }` | Stop scheduling. Read the terminal run with `observe`. |
| `.Parked { wake_at_ms: .Some(at) }` | Schedule another drive at the absolute Unix millisecond deadline. |
| `.Parked { wake_at_ms: .None }` | Wait for an external signal, answer or cancellation and schedule a drive when it arrives. |
| `.Unfinished` | Work is due but this drive could not finish it. Back off and check ownership before retrying. |

The default `flows.default_hold_ms` is 5,000 ms. If the workflow itself parks for a shorter or equal delay, the host releases ownership, waits on the supplied clock and resumes when due. Each drive can do this at most 64 times. Pass `host.drive(plan, 0)?` to hand future wakes back immediately. A clock that cannot advance fails with `clock_unavailable` and leaves the durable deadline in place.

`host.next_wake(id)?` reads the store's current wake estimate without an interpreter. It returns `.None` for an unknown ID, a settled run, a quarantined wait or an unanswered event with no deadline. A pending admission, a due completion or an unowned cancellation is ready now. Active claims and owners take precedence. Their estimated wake is a time to check again. It never permits a takeover on its own. The normal recovery checks still apply.

```sh
db="$(mktemp -d)/hosted.db"
dist/durable-flow "$db" "$helper" drive Cora  # Parked
dist/durable-flow "$db" "$helper" wake        # null
dist/durable-flow "$db" "$helper" approve
dist/durable-flow "$db" "$helper" wake        # due now
dist/durable-flow "$db" "$helper" drive Cora  # Settled
python3 -B packages/flows/example/check_hosted.py
```

The [process test](example/check_hosted.py) counts real claims, releases, successful attempts and consumed events. The [clock tests](example/src/hosted_tests.blood) use virtual time for deadline and restart behavior. The [ownership test](sqlite/src/hosted_tests.blood) acquires real SQLite claims and checks both sides of the lease deadline. This implements the local, unbudgeted `EngineStore.drive` contract. There is no background scheduler, step budget or `Yielded` result. Storage and preflight errors still propagate.

### Interrupt a registered execution

The process recovery check also runs the parked and active cancellation cases. Use `python3 -B packages/flows/example/check_interrupt.py` to repeat just those cases after building both executables.

Use the same flow name and execution ID that you passed to `runtime.plan`. A control process needs the registered definition and a trusted database handle. It can request cancellation and poll for results without an interpreter or a lease. Check the caller's permissions in your application before giving it either operation.

```blood
// In place of sending the approval to the parked letter above
let id = receipt.run_id
assert host.interrupt("letter", id)? is .CancelRequested { .. }
assert host.interrupt("letter", id)? is .AlreadyRequested { .. }
assert host.resume(id)?.status() == "cancelled"
assert host.poll("letter", id)?.is_none()
```

A missing ID or another flow's ID returns `.Ignored`. A finished run returns `.Terminal { status }`. For a live run, the request commits before the worker can act on it. Both `.CancelRequested` and `.AlreadyRequested` carry the same original `requested_at_ms`. A refused write fails with `cancel_request_failed` and can be retried. A different registered definition fails with `plan_changed`. Neither case authorizes a new action. `host.observe(id)?` exposes `cancel_requested_at_ms` separately from terminal status.

- **Pending or suspended** — Call `host.resume(id)?` to settle the cancellation. Keep the original workflow registered and provide an interpreter. Once the engine confirms the recorded request, saved input, graph identity and lack of an owner, it can cancel without looking up handlers or starting actions. This also lets you replay the cancelled result after a handler changes version or is retired. A waiting signal or human answer is refused, and a signal that arrived earlier cannot restart the workflow. There is no background sweeper.
- **Running** — The owner sees the request at a workflow boundary or through the active lease monitor. A long handler can call `call.interrupted()` at a safe point or `call.wait_interrupted(timeout_ns)` with `std.tasks.Tasks`. Both also detect lease loss. Without a monitor both immediately return `false`. If a stop leaves the outcome unknown, return `flows.Outcome.unresolved()`. The engine decides how to settle the run.
- **Finished** — Existing results stay intact. A cancelled `Run` preserves committed outputs. Its interrupted attempt may still say `running` in the journal because no action result was reported. Use the run status to decide whether the workflow finished.

If a worker dies after a cancellation request, `recover_local` can also settle without its handlers. The owner must be stale, local and confirmed dead. A changed heartbeat or owner invalidates the probe. The store checks the original lease and transfers ownership atomically before cancellation. Ordinary execution, submission, `run(plan)` and recovery without a cancellation still require the registered versions. A changed workflow still fails with `plan_changed`.

The result channel follows Smithers `FlowRuntime.poll`. Missing IDs fail with `execution_not_found`. A run of a different flow, an unsettled run or a cancelled run returns `.None`. A completed or failed run returns `.Some(run)`. Use `observe` to distinguish those states.

```sh
db="$(mktemp -d)/interrupted.db"
dist/durable-flow "$db" "$helper" run Cora
dist/durable-flow "$db" "$helper" interrupt
dist/durable-flow "$db" "$helper" resume
dist/durable-flow "$db" "$helper" status  # cancelled
dist/durable-flow "$db" "$helper" poll    # null
python3 -B packages/flows/example/check_interrupt.py
```

The [process check](example/check_interrupt.py) also interrupts a live `publish` handler from another process and verifies the saved request, outputs and attempt counts. Control is cooperative and scoped to one registered top-level run, including inline calls. The adapter has no forced interruption, separate descendant runs, compensation handlers or Smithers authority ceilings. A request cannot undo an external action.

### Recover a worker that exited mid-action

Call `host.recover_local(id)?` only when the database records a running workflow. The host checks for a heartbeat **more than 30 seconds old**, the same host ID, a different valid PID and a signal-zero response of `ESRCH`. The probe sends no signal. A stopped or unresponsive process still owns its work. Separate containers with independent PID namespaces need distinct host IDs.

| Result | What to do |
| --- | --- |
| `owner_alive` | Leave the run alone. PID reuse or a permission error also preserves ownership. |
| `liveness_unconfirmed` | Check the process service. An unknown result cannot justify a takeover. |
| `recovery_precondition_changed` | Read status again. Use `resume` for pending and suspended runs, and `observe` for finished runs. A fresh heartbeat, a different host or an outstanding claim also prevents recovery. |
| `busy` | Another worker changed the row or lease. Read status again before making a new decision. |

With a trusted supervisor, provide `smithers.run_store.HostLiveness` to `host.recover(id)` or `Runtime.recover`. Its `inspect(owner, claimant)` receives both full identities, including their nonces. Only return `.Missing` when the previous process is known to have exited. A custom probe cannot bypass the local host and heartbeat checks. The engine checks the original owner, nonce, status and heartbeat again before activation. A renewal invalidates the decision even if the new heartbeat is still stale. This path keeps the same PID off limits even after a nonce change.

The [process test](example/check_recovery.py) starts a second action after consuming the approval, stops its process, checks refusal, then terminates it and checks recovery. It ages the two lease timestamps only in a private fixture. The [race test](sqlite/src/recovery_tests.blood) changes a heartbeat from inside the probe and verifies that the old decision is refused.

### Recover a retry after restart

Use the same policy with `host.run(plan)` or `host.submit(plan)` and `host.resume(id)`. The SQLite host waits inside the drive, renewing its lease as needed.

- A declared policy keeps the start of the first surviving attempt as its expiration origin. A fresh drive recomputes the remaining wait from the recorded finish.
- An implicit infrastructure retry computes its delay at resume time using the last attempt number. SQLite anchors the two-hour limit to the minimum start timestamp across consecutive surviving attempts. If all those timestamps are in the future after a clock correction, the current drive uses its own wall time. Once a corrected attempt starts, its timestamp bounds future restarts. For example, after starts at 86,400,000 ms and 5,000 ms, a reopened run expires at 7,205,000 ms. Exactly five seconds left permits one final start at expiry. Less time leaves the last typed failure intact.

Policy, read-only declaration or key drift returns `plan_changed`. Resuming after expiry returns the saved failure without another invocation.

The [clock regression tests](example/src/infra_clock_tests.blood) reopen the database before and after a correction. A custom store with nonmonotonic timestamps must implement `AttemptStore.infrastructure_survivors` to compute this minimum within the same contiguous rows. The default delegates to `survivors` for stores with monotonic starts.

After building the executables above, try the [lookup consumer](example/src/retry.blood) in separate processes.

```sh
db="$state/retries.db"
dist/durable-flow "$db" "$helper" retry hold      # fetch 1, then clock_unavailable (exit 2)
dist/durable-flow "$db" "$helper" retry changed   # plan_changed (exit 2)
dist/durable-flow "$db" "$helper" retry resume    # fetch 2 and fetch 3
dist/durable-flow "$db" "$helper" retry resume    # same result, no lookup
python3 packages/flows/example/check_retry.py
```

Only this demo deliberately freezes the first process’s clock and injects a virtual clock in later processes. The [process check](example/check_retry.py) reads the journal to confirm the same step identity, three attempts at 0, 13 and 33 ms, and a separate expired run with one attempt.

### Resume a branch in another process

Use the executables and helper path from the letter example. The first command normalizes the name and parks the workflow. The signal selects French. The next process runs the French arm and the join. A second resume returns the same result without invoking either handler again.

```sh
db="$(mktemp -d)/greeting.db"
dist/durable-flow "$db" "$helper" branch run '  Zoë  '
dist/durable-flow "$db" "$helper" branch fr
dist/durable-flow "$db" "$helper" branch resume
dist/durable-flow "$db" "$helper" branch resume
python3 -B packages/flows/example/check_branch.py
```

The [process test](example/check_branch.py) checks both language choices and reads the SQLite attempts. It also tries a different name and a changed English action version. Both fail with `plan_changed` even when French was chosen. The [consumer tests](example/src/branch_tests.blood) cover a wait inside a selected arm, preflight, failure propagation and scoped calls.

### Verify restart and replay

After building both executables, run

```sh
blood test --guard --engine native packages/flows/example/src packages/flows/sqlite/src
python3 packages/flows/example/check_restart.py
python3 packages/flows/example/check_recovery.py
```

The [native tests](example/src/durable_tests.blood) replace the interpreter across handles and make repeat invocation of a settled step fail. The [process test](example/check_restart.py) reads the engine journal and checks that two distinct processes performed exactly two successful action attempts and consumed one signal.

## Ask for a human decision

The [review example](example/src/review.blood) replaces the letter workflow’s ordinary event with a durable `system/human-task` step. The same registered `draft` and `publish` actions run on either side. A task accepts `.Ask` for text, `.Confirm` for a boolean, `.Select` for one option, `.Rank` for an ordered permutation or `.Json` for a value checked against the supported JSON Schema subset.

```blood
let release = flows.HumanTask {
    name: "publish#雪", kind: .Confirm, prompt: "Approve this letter?",
    allowed_principals: .Some(["local-reviewer"]),
    max_attempts: .Some(3), timeout_ms: .Some(300000.0),
}
let approval = release.call("approval")?
approval.after(draft.planned())
publish.when(approval.planned(), true, false)?
```

Use `flows.Input.from(approval.planned())` to pass the answer into an action, or select a field with `approval.planned().get("decision")`. Read final values with `run.value<T>("approval")?`. `false` is a valid confirmation answer. In this example it skips publication. A missing attempt budget defaults to ten, and an omitted timeout leaves the task open without a deadline.

### Bind the reviewer

`host.question(id)?` returns the parked token, the exact published `question` and optional `wake_at` deadline. It is a trusted host read. Authorize the caller before displaying the prompt, options, schema or principal list. The question may remain visible between delivery and resume. A form can use `question.validate(value)?` to preview a complaint and `question.is_principal_allowed(id)` to check the task’s list.

For `host.answer(token, value)?`, supply a `flows.Reviewer` layer. Its `principal(run_id)` returns the host-authenticated identity for this run, or `.None` to refuse access. The example binds its local operator only to `review-1`. A production host must authenticate callers independently of the submitted value and token.

```blood
let .Some(open) = host.question("review-1")? else { return }
let delivery = provide { LocalReviewer } { host.answer(open.token, true)? }
if delivery == .Completed || delivery == .Existing {
    let run = host.resume("review-1")?
    // Inspect run.status() and ask for the current question if it parked again.
}
```

SQLite checks the current approval token, allow-list, cancellation and deadline in the write transaction. `.Completed` records the first answer. `.Existing` preserves that answer on duplicate delivery. `.Forbidden` denies the reviewer. `.NotWaiting` covers inactive, expired and stale waits. `.InvalidAnswer` rejects an out-of-bounds JSON value before storage. A malformed token fails with `token_invalid`. `host.signal` cannot satisfy an approval.

On resume, the engine validates the recorded answer against the question. An incorrect answer spends one attempt. The next attempt gets a new token and keeps the original deadline. At the exact deadline a new answer is too late, while a previously recorded answer can still win on a later resume. `run.human_failure()` exposes the typed failure code, task, attempts, rejection history and message. Invalid authoring such as an empty selection fails before submission.

### Try a rejected answer and a retry

Use the two executables built above. Every command opens a new handle. The first answer is a JSON string, which the confirmation task rejects. The next answer is a boolean.

```sh
state=$(mktemp -d)
db="$state/review.db"
helper="$PWD/dist/smithers-blood"
dist/durable-flow "$db" "$helper" review run Ada > "$state/first.json"
dist/durable-flow "$db" "$helper" review question
first=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["waitingToken"])' < "$state/first.json")
dist/durable-flow "$db" "$helper" review answer "$first" '"yes"'
dist/durable-flow "$db" "$helper" review resume > "$state/second.json"
second=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["waitingToken"])' < "$state/second.json")
dist/durable-flow "$db" "$helper" review answer "$second" true
dist/durable-flow "$db" "$helper" review resume
python3 packages/flows/example/check_review.py
```

The [process test](example/check_review.py) alternates the public consumer with `smithers-blood human-task answer`. It checks the stored question and tokens, one shared deadline, a single rejection and the two action attempts. The [native tests](example/src/review_tests.blood) cover all five question kinds, authorization and replay at the deadline.

## CI batches

`flows.schedule(selected, audit)` is a pure preflight. It groups fragments by project and returns a `Schedule` with ordered `selected` and `audit` vectors. Each project in the result is a single invocation. Commands for a project must agree across both phases. The [paired OpenCode runner](../ci/report/PAIR.md#run-directly-on-two-checkouts) uses this API to check both file lists before any Bun process starts.

If a host needs shorter processes, call `flows.schedule(selected, audit, 64)`. The optional positive limit splits each existing argument list into consecutive groups. It never combines two original batches. The [batch tests](src/batch_tests.blood) cover the interaction with UTF-16 argument limits.

The independent `flows.run(selected, audit)` entry point launches Bun through the caller’s process and stdio services. `flows.execute(selected, audit)` uses a supplied `flows.BatchAction` layer. Both run at most three projects at once, serialize each project’s batches, and report a false green when a successful selection misses a failing audited test.

Each Bun batch gets its own 20-minute deadline by default. Pass `flows.run(selected, audit, timeout_ns)` to set a positive duration in nanoseconds. `opencode --run` uses the same trusted [compiled deadline](../ci/src/COMPARE.config.blood) as direct comparison. The clock keeps running through stdout reads and process exit. On timeout the runner aborts the child process group, reaps the child and returns `std.sys.IoError` with kind `.TimedOut`. The CLI exits with code 2 after the running workers finish. It prints no partial JSON and skips the audit if selection timed out. A test failure with a normal exit code still permits the audit.

Supply package-relative file arguments such as `./src/basic case.test.ts`. Each argument stays intact. The runner groups fragments by project in input order before splitting at the upstream 24,000 UTF-16 code unit boundary. A project uses the same working directory and base arguments across selection and audit. Empty fragments start no work. Conflicting commands, embedded NULs, option-like file names without a `./` prefix and paths escaping the project fail with `std.sys.IoError` of kind `.Invalid` before any test starts. This is a check on argument text. The caller still owns checkout trust and filesystem containment.
