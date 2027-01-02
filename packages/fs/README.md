# Smithers file routing

`fs` exposes the Blood namespace `smithers.fs`. It follows
[`@smthrs/fs` at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/fs).
Use it to list a tree of flow metadata, decode command text and run a
selected, registered flow. The package has no ambient capabilities.

## A runnable consumer

Declare `Dep { name: "fs" }` and `Dep { name: "registry" }` in the consumer
package. This example constructs measured discovery data and registers one
compiled handler. The stand-alone router needs no permissions. A source digest binds a
declaration to the bytes that were scanned. Only the host can bind that path
to a native implementation.

```blood
namespace routing_example;

priv layer Echo: smithers.fs.FlowInvoker {
    fn invoke(invocation: smithers.fs.Invocation) -> Option<std.json.Value>
        fails { smithers.fs.FsError, smithers.fs.InvocationError } {
        if invocation.name != "demo/echo" || invocation.flow.name != "echo" {
            fail smithers.fs.InvocationError.Failed
        }
        invocation.input.clone()
    }
}

pub fn demo() -> bool fails { smithers.fs.FsError } {
    let path = "/flows/demo/echo/flow.blood"
    let source = "namespace example; pub fn echo(n: i64) -> i64 { n }"
    let declaration = smithers.registry.FlowDescriptor {
        name: "demo/echo", description: "Echo a number", path: path.clone(),
        body: .Module { path: path.clone(), content_digest: .Some(smithers.registry.digest(source)) },
        input: .Module { path: path.clone(), field: .Input },
        output: .Module { path: path.clone(), field: .Output },
        effects: smithers.registry.Effects {
            reads: [], writes: [], mode: .Hermetic, on_conflict: .Serialize, tier: .Sealed,
        },
        capabilities: [], model_invocable: true,
        provenance: smithers.registry.Provenance { source: "flows", root: "/flows" },
        frontmatter: std.json.object().finish(),
    }
    let inventory = smithers.fs.scan_files(
        smithers.fs.ScanConfig { root: "/flows" },
        [smithers.registry.File { path: path.clone(), contents: source.clone() }],
        [move declaration],
    )?
    if !inventory.warnings.is_empty() { return false }
    let commands = smithers.fs.CommandSurface.make(inventory.routes)?
    let listed = commands.list()
    if listed.len() != 1 || listed[0].name != "demo/echo" { return false }

    let binding = smithers.fs.Binding {
        source_path: move path,
        flow: smithers.fs.Loaded {
            name: "echo", input: smithers.fs.Schema.make(r#"{"type":"number"}"#)?,
            output: smithers.fs.Schema.number_from_string()?,
        },
    }
    provide { smithers.fs.Modules.Registered([move binding]), Echo } {
        let decoded = commands.parse("demo echo 42")?
        let direct = commands.call("demo/echo", decoded.input)?
        let encoded = commands.execute("demo/echo --input 42")?
        direct is .Some(n) && n.as_i64() == .Some(42) && encoded is .Some(.Str("42"))
    }
}
```

## Choosing a boundary

A router needs only `fs`, `registry`, `plan` and `canonical` from this workspace. Its [optional directive adapter](directive) links `core` so it can return an actual `smithers.placement.Placement`. Keeping this dependency separate lets the router run with no database, FFI declaration or host capabilities.


| Entry point | Input and behavior |
| --- | --- |
| `scan(config)` | Requires `smithers.registry.Discovery` and `Companions`. Projects absolute POSIX source paths relative to the configured root. Preserves the order and content of registry diagnostics. |
| `scan_files(config, files, modules, directories)` | Uses the registry's in-memory inventory. Directories and compiled module declarations are optional. Mismatched module bytes produce a diagnostic and no command. |
| `scan_directory(config, modules)` | Requires `std.sys.Fs`. Resolves a relative or absolute directory, reads bounded regular entry files, and checks UI companions without reading their contents. |
| [`smithers.fs.directive.compile(literal)`](directive/src/directive.blood) | Add `Dep { name: "fs.directive" }` for this conversion. Compiles the registry's client, local, sandbox or remote placement into `smithers.placement.Placement`. Placement conveys intent. Authorization belongs to the host. |
| `CommandTree.make(routes)` | Validates every route before filtering. `traverse()` returns segment preorder. `resolve(argv)` chooses the longest prefix and preserves the remaining argv. `resolve_exact(argv)` refuses any suffix. |
| `CommandSurface.make(routes)` | Lists only model-visible modules. `parse` needs `Modules`. `execute` and `call` also need `FlowInvoker`. A hidden or missing command never invokes the handler. |
| `create_cli(name, routes)` | Provides the local Incur grouping and selection rules. `paths()` projects registered positional paths. `select(argv, complete)` returns a selection or `.None` for discovery and unknown routes. `selection.execute()` runs the supplied handler. |

Put a native command in `<root>/<command>/flow.blood`. Compile the handler with your application, bind its declaration to a trusted digest of the source and register the path. Discovery never executes a file. Missing or stale metadata prevents that route from appearing. In a mixed directory `flow.blood` wins, followed by `flow.ts`,
`flow.vibe`, `flow.mdx` and `SKILL.md`. Markdown and skills remain visible in
scan results. Only modules can reach a command. A group with its own command
advertises that command under `self`. A child claiming that segment causes
`duplicate_route`.

Route segments and lookup tokens use NFC. Source paths, original argv and
unconsumed arguments retain their spelling. UTF-16 order applies to both the
sorted scan and the tree's per-level traversal. Command text supports quotes,
escapes, repeated flags, `--no-flag`, `--flag=value` and the `--` terminator.
A boolean option leaves the next positional untouched. The lexer performs
no shell expansion.

## Host responsibilities and limits

- Use trusted, compiled `Modules` declarations. `Modules.Registered` requires
  a unique exact source path. A second visibility check at load time catches
  a declaration that changed after discovery. Blood never imports JavaScript,
  evaluates a discovered file or infers a grant from metadata. An invoker must
  enforce policy before effects. Use `FlowInvoker.Noop` to deny all execution.
  Only raise `FsError` for intentional public diagnostics. Translate private
  handler failures to `InvocationError.Failed`.
- Use `scan_directory` on a stable, caller-controlled tree. It rejects symlink
  entry files and symlink roots, skips symlinked directories and UI links, and
  cannot prevent concurrent replacement of ancestor directories. For hostile
  or changing trees inject a confined snapshot. The registry inventory
  requires normalized POSIX paths up to 4,096 bytes without backslashes.
  Injected discovery and direct routes preserve literal POSIX backslashes.
  Directory scanning limits reads to 4 MiB per file and 64 MiB in total, with
  32 directory levels and 32,768 listed entries. Provide a measured descriptor
  for every module. A host without one gets registry warnings for those files.
- `Schema.make` accepts a JSON schema for a finite scalar, string enum,
  homogeneous array or closed object. Outer object fields can be optional.
  Nested fields use the checked `smithers.plan.Schema` subset. Unsupported
  constraints and open objects fail closed. `Schema.void()` represents
  undefined as `.None`. JSON null is `.Some(.Null)`.
  `Schema.number_from_string()` maps finite numeric text to decoded numbers.
  Direct calls validate decoded JSON and reject unexpected fields.
  Arbitrary Effect transforms, native dates, references, unions and tuples
  are outside this subset. Inline metadata cannot replace the loaded schema.
- The command tree permits 256 routes, 64 levels per route and 4,096 segments
  overall. Commands are bounded to 65,536 UTF-8 bytes and 4,096 tokens of up
  to 16,384 UTF-16 units each. The JSON boundary enforces a 1 MiB encoded
  budget, 64 container levels, 8,192 nodes, 4,096 members per container,
  65,536 encoded bytes per string and 1,024 per key.
- The native CLI projection consumes argv without transport flags. The caller
  owns help and error rendering, formatting, lifetime and cancellation.
  It supplies completion state explicitly. No HTTP, OpenAPI or MCP server,
  module import timeout, terminal adapter or process exit is installed.
  `paths()` enumerates metadata paths only.

## Verification

The [consumer workspace](../../test/consumer_workspace.py) uses the frozen package graph. The routing example needs only the router and registry dependency trees. The comparison also stages `fs.directive` and its workflow dependencies.

From the workspace root, run the guarded native tests and scoped linter.

```sh
blood test --guard --engine native --all-reaching packages/fs/src
blood lint packages/fs/src
python3 -B packages/fs/test/consumer.py
python3 packages/fs/test/consumer.py "$SMITHERS_REPO" "$TRUSTED_NODE_MODULES"
```

The first Python command tests the example in a fresh, capability-free workspace with native guards and AddressSanitizer. The last command includes the directive adapter. It
extracts just the required sources from the pinned Smithers Git revision,
then runs Bun with installation and env files disabled. Supply a trusted
node_modules directory containing the matching VibeLang compiler and loader,
runtime, Effect, Incur and type dependencies listed in `test/consumer.py`.
Use the Smithers lockfile's patched dependencies. No packages are installed.

The oracle reads the pinned router fixture as inert text and compares both
the upstream discovery projection and the independently measured native
routes. It exercises the original lexer, flags, tree, command surface,
placement and Incur functions. Only seven reviewed static schema fixtures are
loaded for command calls. The handler is local and Incur's request handler is
called in memory.
