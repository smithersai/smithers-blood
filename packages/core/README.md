# Core Markdown flows

Use `smithers.discovery.Discovery.Filesystem` for the existing path-named catalog and warning stream. To inspect the full declaration for one selected entry, supply its file path and catalog ID under a `std.sys.Fs` layer.

```blood
let flow = smithers.markdown.load("flows/review/flow.mdx", "review")?
```

The loader reads at most 4 MiB from a regular UTF-8 file, refuses a symlink at the leaf and preserves the catalog ID. Supply a trusted parent directory. Discovery remains a description-only scan, so a catalog row can still fail full validation.

For text already in memory, `smithers.markdown.parse_skill(text)` validates Agent Skills fields and retains the YAML document for inspecting extras. `lower_skill(text)` turns only the name, description, allowed tools and prompt into metadata. Its model defaults to `smart`. Extra skill fields never grant capabilities or select a host.

`smithers.markdown.lower_markdown(text, name)` accepts fenced MDX. Omit the second argument to use the frontmatter name.

```mdx
---
name: review
description: Review a proposed change
model: [smart, fast]
capabilities: []
effects: {reads: [src/**], mode: hermetic, onConflict: serialize}
budget: {tokens: 12000, onExceeded: fail}
deadline: 5 minutes
sandbox: {provider: container, network: none, memoryMib: 512}
---
Review the supplied arguments.
```

Models and called flows retain declaration order. Capabilities and effect paths are sorted and deduplicated. A missing capability ceiling inherits caller policy. An explicit empty list denies every capability. A sandbox selection implies sandbox placement and conflicts with local, client or remote placement. `smithers.placement.Placement` supports the four serialized upstream tags and optional image, profile and target on remote or sandbox placements.

## Running a Markdown call

Both loaders return a `smithers.markdown.Flow`. Author a call with one typed argument, plan it without an implementation, then provide a named host to run it. This example previews the prompt entirely in memory.

```blood
namespace preview;

priv layer smithers.markdown.Host.Preview: smithers.markdown.Host {
    fn supports(name: str) -> bool { name == "preview" }

    fn invoke_replayable(request: smithers.markdown.Invocation) -> str fails { smithers.markdown.HostError } {
        let flow = request.flow
        if flow.placement.is_some() || flow.sandbox.is_some() || flow.budget.is_some() || flow.deadline_ms.is_some() {
            fail smithers.markdown.HostError { code: "unsupported", message: "Preview cannot enforce runtime limits" }
        }
        request.prompt.clone()
    }
}

test "preview a Markdown prompt" {
    let flow = smithers.markdown.lower_markdown("---\nname: preview\ncapabilities: []\n---\nReview")?
    let call = flow.call(smithers.markdown.Input { args: "change 42" })
    provide { std.sys.Random.Fixed, std.tasks.PoolTasks, smithers.markdown.Host.Preview } {
        let plan = call.plan("preview-42")?
        assert plan.execute()? == "Review\n\nchange 42"
    }
}
```

`call.graph()` projects the authored graph. The namesake action at `root.flow` receives `{"args":"…"}`. Its string result flows to `root` along a value edge. Both nodes retain the payload, placement and ordered ceiling groups. The projection omits internal engine records and upstream diagnostics. The native workflow key binds the input, declaration and caller context. It uses Blood's engine format.

Supply an optional second argument to `flow.call` for a model caller or a constrained host.

```blood
let context = smithers.markdown.Context {
    caller: .Model,
    ceilings: [["fs:read:src/**"], ["fs:read:src/docs/**"]],
    base_directory: .Some("/trusted/skills/review"),
}
```

- The default caller is `.Direct`. A model caller cannot plan a flow with `modelInvocable: false`. The optional resource directory is included in the rendered prompt. Core opens no resources. Empty arguments add no suffix. Otherwise two newlines and the exact argument text follow the body or resource block.
- Use `request.flow.models` and `request.flow.flows` for the ordered advisory seats and collaborators. Core never selects a provider, retries another seat or runs a collaborator. The original prompt and typed arguments remain available in `request.flow.prompt` and `request.input`.
- Check `request.allows(action, resource)` before performing any protected operation. Each group is a union, and every group must allow the request. The flow and action each add their declared ceiling. Without any caller or declaration ceilings, recognized operations are unrestricted by this check. Pass `ceilings: [[]]` to deny all. Malformed patterns grant nothing. In particular, `fs:read` needs a resource such as `fs:read:src/**`. A host still needs its own authority for every operation.
- Missing implementations fail preflight with `flows.Error` code `unknown_action`. A typed `HostError` returns through the failure channel. Successful output is always a string, even when it resembles an encoded error.

## Launch an approved registry entry

For a discovered flow or skill, use the [registry](../registry/README.md) to measure and resolve the source. Supply an execution digest previously approved by the trusted host. A digest taken from the current unreviewed input tells you what is present but cannot confer approval. The optional snapshot store supports recovery of an approved version when the current file changes.

```blood
let source = catalog.resolve(inventory, "review", .Some(approved_digest.clone()), store)?
let selected = smithers.markdown.from_registry(source, approved_digest)?
let input = smithers.markdown.Input { args: r#"{"branch":"topic"}"# }
let caller = smithers.markdown.Context { caller: .Model, ceilings: [["fs:read:src/**"]] }
let call = selected.call(input, caller)?
let plan = call.plan("review-42")?
let result = plan.execute()?
```

The [tested consumer](src/registry_consumer_tests.blood) supplies an inert host, scheduler and randomness. Declare both `core` and `registry` in the consumer manifest. The [adapter](src/registry.blood) rejects a different digest, a module, a non-Markdown schema or a conflicting resource directory. The host owns path confinement, approvals and every protected operation. The adapter opens no files and evaluates no prompt content.

* A project source can allow undeclared capabilities to inherit the caller's policy. A skill library's default empty list stays empty, including when it names allowed tools. Explicit ceilings apply at both the flow and action boundary. Model callers cannot plan a descriptor with model invocation disabled.
* The registry supplies the models, collaborators, inferred effect tier and limits. A deadline without a budget remains a flow deadline. A host must enforce the requested placement and limits or refuse the call.
* Named inputs use the registry's single-pass substitution and blank-value defaults. The action gets the original argument string, the rendered prompt and the approved execution digest. Its workflow key binds the source digest and rendered bytes. A source-only change such as a YAML comment requires fresh approval even when the rendered prompt stays identical.

Use `selected.call` for a measured launch. `selected.declaration()` gives an inspection copy. Calling that copy, loading a file directly or using `lower_skill` authors a standalone flow without the registry binding. Those paths retain their original call identities.

### Compare with Smithers

The [offline reference](test/registry_reference.ts) calls the original `MarkdownFlow.fromMarkdown`, `toCoreFrontmatter`, `fillInputs`, `renderPrompt` and `Markdown.lowerMarkdown` from Smithers `ab9230be5`. It checks the digest for 12 projected signatures and 60 prompt outcomes against [the Blood vectors](src/registry_tests.blood). Use a trusted source checkout, Bun and installed package directories for Effect 4.1.1 and YAML 2.9.1. These fixtures do not load a project module or contact a provider.

```sh
bash packages/core/test/registry_reference.sh "$SMITHERS" "$EFFECT" "$YAML"
blood test --guard --engine native --all-reaching packages/core/src/ packages/core/sqlite/src/
```

## Durable Markdown and skill runs

Use the optional [core-sqlite adapter](sqlite/README.md) for a persistent top-level invocation. It accepts the same lowered `Flow`, `Input` and trusted `Context`. A local registration pins the host implementation version. The engine records a non-replayable action, restores completed values or typed domain failures and refuses a second dispatch if the first outcome is unknown.

The [offline example](example/src/main.blood) reads a synthetic response from standard input. The [restart check](example/check_restart.py) submits and reopens both kinds of flow in separate processes and verifies their SQLite attempt and effect records.

## Scope and limits

The frontmatter reader looks for a closing fence within 64 KiB after the opening line and limits YAML to depth 32, 8192 nodes and 64 aliases. It rejects duplicate or reserved mapping keys, non-scalar keys, cyclic aliases and unknown fields inside effects, budgets and sandbox selections. Deadlines accept positive whole milliseconds or whole units from milliseconds through weeks. A legacy budget deadline is validated and discarded. At least one actual budget ceiling must remain.

`Plan.execute` uses the store-free, replayable subset of `flows`. Repeating that call may invoke its host again. The declared action tier defaults to `.Irreversible`, so supply only replay-safe implementations to `Plan.execute` and refuse irreversible work there. The host must enforce or refuse placement, sandbox, budget, deadline and effect requirements before starting work. Core does not load TypeScript or Vibe modules, start agents, enforce wall-clock timeouts or provision remote execution.

The package requires no ambient capabilities. Native tests use the scheduler and fixed randomness. Run `blood test --guard --engine native --all-reaching packages/core/src/` from the workspace root. The reference tests compare 60 ordered graph projections and three prompt renderings against Smithers' Markdown and registry implementations.
