# Author Smithers plans in Blood

`smithers.plan` builds a sealed, in-memory subset of the [Smithers graph](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows/flow/src/Graph.ts). It has no host capabilities. The existing `smithers.scheduling` namespace still handles dependency admission and rehearsal.

A checked graph has two consumers.

- `graph.drafts()` emits the JSON request for `smithers-blood plan compile`. The existing plan store compiles the material, derives keys, checks conflicts and verifies approvals.
- `smithers.flow.from_graph(graph)` produces an executable native flow. Its actions carry the same version and declaration digests as the stored-plan projection.

See the [external consumer and reference fixtures](../flow/src/plan_graph_tests.blood) for complete examples with a registered handler.

## Build a call from a projected result

Add the `plan` dependency to a Blood package. This example constructs a static sequence. The authoring symbols `person`, `answer` and `response` help build references. The emitted ids follow Smithers structural addresses such as `root.andThen` and `root.then`.

```blood
let text = smithers.plan.Schema.make(r#"{"type":"string"}"#)?
let person_schema = smithers.plan.Schema.make(
    r#"{"type":"object","properties":{"name":{"type":"string"}},"required":["name"],"additionalProperties":false}"#
)?
let greet = smithers.plan.Action {
    name: "hello", implementation_version: "v1", payload: person_schema.clone(),
    success: text.clone(), error: text.clone(),
}
let person = smithers.plan.Node.succeed(
    "person", smithers.plan.Payload.json(r#"{"name":"Marta"}"#)?, person_schema
)?
let input = smithers.plan.Payload.json(r#"{"name":null}"#)?
input.bind(["name"], person.planned().get("name"))?
let answer = greet.call("answer", input)?
let graph = smithers.plan.build("p", "example", person.and_then("response", answer)?)?
```

Each `Payload.bind` target must be an existing JSON null. `Payload.from` uses a planned value as the whole argument. Project object fields and canonical array indices with `get`. Paths must match the declared schema and must resolve at execution. A runtime array can still be too short. The engine refuses that reference before dispatching its consumer.

The first material input carries the literal and its `PlannedInput` markers. Every occurrence gets a separate `Ref`, ordered by UTF-16 object keys and array positions. A `Pending` edge records sequencing independently of projected data. `Node.all` joins its named members in JavaScript enumeration order. `Node.priority` propagates to descendants without explicit priority. `Node.fail_with` declares a typed failure.

## Bind an inline flow

```blood
let welcome = smithers.plan.Flow {
    name: "welcome", payload: greet.payload.clone(),
    success: greet.success.clone(), error: greet.error.clone(),
}
let request = smithers.plan.Payload.json(r#"{"name":"Jean"}"#)?
let call = welcome.bind_call("welcome", request) { payload => greet.call("inner", payload)? }?
let inlined = smithers.plan.build("p", "example", call)?
```

`bind_call` evaluates a pure authoring callback once with the inert payload. Use `payload.get("name")` to forward only one field. `Flow.call` accepts an already authored body. Both paths check the input, the body's result and declared errors. The nested result appears at `root.flow` and the outer call refers to it.

`Action.from_call` and `Flow.from_call` read the corresponding `material.body` JSON object. Supply the matching native implementation yourself. A native static node carries the upstream `static-node/v1` identity. A captured inline declaration can retain its explicit `sha256-source-captures/v5` identity. This metadata does not prove that the native implementation is equivalent to the original. The importer never evaluates JavaScript or grants a capability.

## Execute with an explicit registry

Use the `flow`, `engine` and `keys` packages for execution. Implement `smithers.flow.SchemaHandlers.declaration(name)` to return a trusted `Option<smithers.plan.Action>` and `invoke(call)` to return an encoded `smithers.workflow.ActionResult`. Register only handlers the application authorizes and keep declarations stable for a run. The registry must be independent of any incoming document.

```blood
let flow = smithers.flow.from_graph(graph)?
provide { Handler, smithers.flow.SchemaActions, smithers.keys.Digest.Native,
    std.sys.Random.Fixed, std.tasks.PoolTasks } {
    let saved = std.json.encode(flow.plan("hello-1", "null")?)
    let result = std.json.decode<smithers.flow.Plan>(saved)?.execute()?
    assert result.status == "completed"
}
```

The [test handler](../flow/src/plan_graph_tests.blood) shows a parameterized layer and checks that a changed schema blocks a saved plan even when the implementation version stays the same. Tests use fixed randomness. Local execution requires scheduler and random capabilities and runs handlers again on replay. Credentials and irreversible work do not belong in a sealed graph.

`SchemaActions` checks the handler's input, success and typed failure. A contract mismatch stops preflight. Invalid handler output raises an engine error. The checked flow includes explicit one-worker limits by default. The stored projection uses the engine's equivalent implicit defaults.

## Supported contract

The schema is a closed draft-2020-12 document with empty definitions. Supported values are null, boolean, string, string enums, finite number, safe integer, homogeneous arrays and closed objects with every property required. Projected schemas must match exactly. Unsupported keywords, duplicate JSON keys, malformed slots, missing sources, inconsistent registrations and unknown declarations are rejected.

The authoring subset includes sealed actions, inline flows, literal success and failure, static sequencing and named joins. It accepts no capability lists beyond the empty flow list, effect or placement claims, remote dispatch, child handoffs, runtime closures or imported execution graphs. The compiler's size limits apply, including 256 bindings or join members and 10,000 nodes. Construction limits JSON nesting to 64 edges.

## Verify parity

```sh
blood test --guard --engine native --all-reaching packages/plan/src
blood test --guard --engine native --all-reaching packages/flow/src
blood lint packages/plan/src
blood lint packages/flow/src
mkdir -p dist
blood build --dev smithers.main -o dist/smithers-blood
bun --no-env-file --no-install packages/plan/test/reference.ts /path/to/smithers/node_modules dist/smithers-blood
```

The last check requires an existing local Smithers dependency tree at `ab9230be5db134584945d7306f01fb7b9ed36cc0` with Effect 4.1.1. It uses the actual `Graph.build`, `Graph.drafts` and `Plan.compile` functions, compares complete plans to the native CLI, verifies each plan, and prints canonical draft and definition fingerprints. The Blood consumer tests independently reproduce those fingerprints. The captured identity depends on the exact reference callback source. No TypeScript dependency is needed to build or execute the native graph.
