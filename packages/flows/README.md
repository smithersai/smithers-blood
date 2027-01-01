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

This host runs replayable actions locally with one attempt. Each invocation executes anew even when given the same run ID. It opens no database and requires neither a Bun executable nor a process grant. Use the SQLite adapter below to preserve progress across invocations. The same plan also exposes `plan.submission_json()` for a custom engine host. Treat the payload and outputs in these JSON documents as application data.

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

Choose an absolute database path in an existing, trusted directory and a stable host ID. `flows.sqlite` resolves the parent directory, creates or migrates the engine database and refuses a symlink at the database file. Pass an absolute path to a trusted matching `smithers-blood` executable. The workflow engine runs in process. During long actions its lease service can launch the supplied executable with the fixed `workflow-pulse` argument to renew ownership. Keep this path under application control. Never derive it from a workflow payload.

### Choose an operation

| Call | Behavior |
| --- | --- |
| `host.submit(plan)` | Checks the registered graph and current action versions. Persists a pending submission without invoking actions. Returns a receipt with `run_id`, `workflow_key` and `status`. |
| `host.start(name, payload)` | Submits a fresh UUID for each call. |
| `host.ensure(name, key, payload)` | Uses the same flow-scoped execution ID as Smithers `Flow.ensure`. Preview it with `runtime.keyed_plan(name, key, payload)?.run_id()`. Reusing a key with different input fails. |
| `host.run(plan)` | Admits and drives the plan until it suspends or finishes. |
| `host.observe(id)` | Reads status, timestamps and any final result from one snapshot without an interpreter. Returns `.None` for an unknown ID. |
| `host.signal(id, name, value)` | Completes the matching active `Node.wait_for`. A second delivery at the same wait returns `.Existing` and preserves the first value. Wrong or inactive waits return `.NotWaiting`. |
| `host.resume(id)` | Reopens the stored input and uses the registered workflow. Restores settled attempts and returns the stored result for a finished run. A missing ID fails with `run_not_found`. |

For a suspended run, `waiting_token()` identifies an event wait and `wake_at()` gives the epoch millisecond deadline for `Node.sleep`. The caller schedules the next resume after delivering a signal or reaching a deadline. A suspended observation has no final result. To recover in another application process, register the same workflow and versions, open the same database and call `resume` with the original ID.

This adapter drives top-level, replayable workflows. The engine can repeat an interrupted action, so use idempotent handlers and change the declared version when semantics change. The host creates a fresh owner nonce for every drive. It supplies no takeover evidence and cannot steal another worker’s active claim. A domain failure is a saved failed `Run`. Authorization, identity and storage errors remain failures of the operation.

For hosts with their own stores, `Runtime.submit`, `Runtime.drive`, `Runtime.observe` and `Runtime.signal` take explicit engine services. The [SQLite adapter](sqlite/src/durable.blood) shows the complete wiring.

### Verify restart and replay

After building both executables, run

```sh
blood test --guard --engine native packages/flows/example/src
python3 packages/flows/example/check_restart.py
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

The independent `flows.run(selected, audit)` entry point launches Bun through the caller’s process and stdio services. `flows.execute(selected, audit)` uses a supplied `flows.BatchAction` layer. Both run at most three projects at once, serialize each project’s batches, and report a false green when a successful selection misses a failing audited test.

Supply package-relative file arguments such as `./src/basic case.test.ts`. Each argument stays intact. The runner groups fragments by project in input order before splitting at the upstream 24,000 UTF-16 code unit boundary. A project uses the same working directory and base arguments across selection and audit. Empty fragments start no work. Conflicting commands, embedded NULs, option-like file names without a `./` prefix and paths escaping the project fail with `std.sys.IoError` of kind `.Invalid` before any test starts. This is a check on argument text. The caller still owns checkout trust and filesystem containment.
