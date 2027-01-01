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

This host runs replayable actions locally with one attempt. Each invocation executes anew even when given the same run ID. It opens no database and requires neither a Bun executable nor a process grant. For durable execution, export the engine submission with `plan.submission_json()` and use a host that supplies the durable engine’s stores and action registry. Treat the payload and outputs in these JSON documents as application data.

## CI batches

The independent `flows.run(selected, audit)` entry point launches Bun through the caller’s process and stdio services. `flows.execute(selected, audit)` uses a supplied `flows.BatchAction` layer. Both run at most three projects at once, serialize each project’s batches, and report a false green when a successful selection misses a failing audited test.

Supply package-relative file arguments such as `./src/basic case.test.ts`. Each argument stays intact. The runner groups fragments by project in input order before splitting at the upstream 24,000 UTF-16 code unit boundary. A project uses the same working directory and base arguments across selection and audit. Empty fragments start no work. Conflicting commands, embedded NULs, option-like file names without a `./` prefix and paths escaping the project fail with `std.sys.IoError` of kind `.Invalid` before any test starts. This is a check on argument text. The caller still owns checkout trust and filesystem containment.
