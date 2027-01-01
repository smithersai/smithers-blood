# Smithers plugins in Blood

`smithers.plugin` has two independent entry points. `Kernel.make` selects **compiled handlers** and runs startup hooks. `load` checks **declarative manifests** against a host catalog and returns the contributions the host can offer. Loading a manifest cannot register a handler, open a file, import a module or execute a command.

Add `Dep { name: "plugin" }` to the consumer. The package has no production capabilities. An application that dispatches hooks supplies `std.tasks.Tasks` and its own handler layer. The [external consumer](test/consumer.blood.in) uses only this package and the standard library.

## Run startup hooks

```blood
namespace editor;

priv layer Hooks: smithers.plugin.Handlers {
    fn invoke(handler: smithers.plugin.HandlerRecord, _input: std.json.Value)
        -> smithers.plugin.HookResult fails { smithers.plugin.PluginError } {
        if handler.plugin == "editor" && handler.hook == "config" {
            let patch = smithers.plugin.Config.parse(r#"{"editor":{"readOnly":true}}"#)?
            return .Value { value: patch.value() }
        }
        fail smithers.plugin.PluginError { code: "hook_failed", message: "handler not installed" }
    }
}

priv fn startup() -> smithers.plugin.Kernel
    needs { std.tasks.Tasks } fails { smithers.plugin.PluginError } {
    let plugin = smithers.plugin.FlowsPlugin {
        name: "editor", version: .Some("1.0.0"), apply: .Harness,
        hooks: [smithers.plugin.HookEntry { name: "config" }],
    }
    let initial = smithers.plugin.Config.parse(r#"{"editor":{"theme":"light"}}"#)?
    provide { Hooks, smithers.plugin.Static } {
        smithers.plugin.Kernel.make([move plugin], initial, smithers.plugin.Options { target: .Harness })?
    }
}
```

The result contains both `editor.theme` and `editor.readOnly`. Read a copy with `kernel.config.value()` or decode a typed record using `kernel.config.decode<T>()?`. The configuration waterfall merges records recursively. Arrays, scalars and null replace their predecessors. The snapshot rejects prototype-control keys, duplicate members and root policy keys `engine`, `retry`, `store` and `plugins`. Merged data must still fit the limits of 1 MiB, 64 container levels, 4,096 total members and 8,192 nodes.

### Select and dispatch

`resolve(plugins, initial, options)?` validates the declarations and selects the requested target before checking active names and hooks. The default target is `.Engine`. For a predicate, set `apply: .Predicate` and implement `Selection.applies` against the initial snapshot. `Static` rejects predicates. `resolve_preset` accepts nested `PluginInput` with explicit disabled entries. `Kernel.start(resolved, initial)?` runs startup on a resolved list. `Resolved.noop()` and `NoHandlers` support an empty installation.

Use `engine_hooks()` to start a custom catalog, append `Hook` declarations, then set `Options.hooks`. A supplied catalog replaces the default. Shared names keep their fixed kinds. Plugins sort by `enforce` and declaration order. For a single hook, its own `order` takes precedence, then plugin `enforce`, then declaration order. Both priorities are `.Pre`, `.Normal` or `.Post`.

| Method on `kernel.plugins` | Return and failure behavior |
| --- | --- |
| `handlers(name)` | Ordered plugin and hook names, safe to inspect without a handler layer. |
| `sequential(name, input)?` | Runs in order, collects results and stops on failure. |
| `parallel(name, input)` | Runs bounded observers and returns failed observers in handler order. Startup exposes `configResolved` failures in `kernel.observer_errors`. |
| `first(name, input)?` | Requires `.First { value }` and stops at the first `.Some`, including `.Some(.Null)`. |
| `waterfall(name, initial, merge)?` | Calls the merge function for each `.Value` patch. `.Void` keeps the prior value. Merge returns `Result<std.json.Value, PluginError>`. |

Dispatch uses one JSON input value per call. Encode several arguments in a record or array. Supply the same trusted handler registry across startup and later dispatch. The default parallel limit is 16, capped at 256. The default per-handler timeout is 30 seconds, capped at 10 minutes. Blood timeouts cancel and join work cooperatively. Handlers that block must observe cancellation. A hook failure names the plugin and hook without recording the handler's input.

When `Options.cache_environment` is present, every selected plugin needs a version. `kernel.plugins.cache_environment()` prepends the ordered, escaped `name@version` identities to the host layers and preserves capability groups. A cache identity conveys no permissions.

## Admit contributions

```blood
let manifest = smithers.plugin.Manifest {
    api_version: 1, id: "notes", version: "1.2.0", title: "Notes",
    description: "Open repository notes.",
    requirements: smithers.plugin.Requires { api: "^1" },
    capabilities: [], uses: ["app/navigate"],
    contributes: .Some(smithers.plugin.Contributes {
        commands: [smithers.plugin.Command {
            id: "notes/open", flow: "app/navigate", title: "Open notes", minimum: .Member,
            args: .Some(std.json.Value.parse(r#"{"to":"/app/notes"}"#)?),
        }],
    }),
}
let host = smithers.plugin.HostFacts {
    points: ["commands"],
    catalog: [smithers.plugin.FlowFacts {
        tag: "app/navigate", minimum: .Member, person_only: false, system: true,
    }],
}
let row = smithers.plugin.Candidate.declare(.Repository, manifest)?
let loaded = smithers.plugin.load(host, [move row])
assert loaded.refused.is_empty()
assert loaded.contributions.commands[0].command.id == "notes/open"
```

Use `Manifest.parse(text)?` for a single document up to 65,536 bytes. To keep per-candidate refusals in a batch, pass the raw `std.json.Value` as `Candidate.manifest`. Supply the tier, owned flow facts, unique catalog and query names, pre-resolved schemas, slash reservations and exact capability grants from the trusted host. A manifest never supplies its own eligibility. Unspecified grants allow no capabilities. Admission is distinct from authorization of an individual user or execution.

The loader admits at most 1,024 candidates by tier and input order. It checks the API and dependency ranges with `smithers.registry.check_compatible`. Invalid and incompatible higher-tier ids stay reserved. Ties for the strongest claim reject every claimant. Dependencies load first. Among ready plugins, built-ins precede repository plugins, then personal plugins, with ids breaking ties. The loader distinguishes actual cycles from dependents blocked by a cycle. Each plugin publishes atomically, including its slash reservations and six-entry header budget. A rejected plugin leaves no partial contributions. The result is deterministic for the same facts and input, with refusals ordered by plugin id.

- Views, slots, commands, keybindings and owned flows are supported. The host advertises the points it accepts. The other recognized points and plugin skills are refused.
- `When.parse` accepts conjunction, negation, `view == owner/name`, `item.field` and `focus.input`. `Keys.parse` supports one or two strokes. `Keys.matches` returns a zero-based index for digits 1 through 9.
- `references` and `bind` traverse JSON values with `$item`, `$event`, `$key`, fields, numeric subscripts and event-selected indices, up to four segments. A missing value fails. JSON null is a real value. The [queue test](src/grammar_tests.blood) binds a digit to an event and the event to a selected row.
- `JsonSchema.resolve` supports the closed Smithers schema subset, local `#/$defs/Name` references, unions and bounded inlining. It rejects credential fields, remote refs and unknown keywords. `schema.validate(value)` returns the first failing path. Validate the **final bound payload** again at dispatch. A reference check alone cannot establish that runtime data matches the flow schema.

## Verification and limits

```sh
blood pkg fetch
blood lint packages/plugin/src packages/registry/src
blood test --guard --engine native --all-reaching packages/plugin/src packages/registry/src
python3 packages/plugin/test/consumer.py
python3 packages/plugin/test/consumer.py "$SMITHERS/packages/smithers/agent/plugin"
```

Without an argument, the consumer compiles both examples above and runs the same fixture twice in fresh processes. The last command also compares against the original modules and needs Bun and a trusted checkout of Smithers at `ab9230be5` with dependencies installed. It builds a separate Blood application in a temporary workspace. The [offline comparison](test/reference.ts) checks original source hashes, calls the original modules and compares complete contribution JSON, refusal owner/reason/path, handler order, observer errors, cache layers, bindings, predicates and keyboard grammar. It repeats the native run in a fresh process and checks the registry's 3,045 version comparisons.

This port uses typed Blood declarations and explicit handler services. It does not load JS, build Effect service layers, render components, implement live subscriptions or run flows. The loader accepts a finite list of exact grants in place of arbitrary tier predicates. JSON inputs omit JavaScript object identity, accessors and prototypes. Diagnostics can differ in wording and coarse malformed-record paths. Replaying admission reconstructs the same results. The kernel does not persist handler effects or deduplicate external writes.
