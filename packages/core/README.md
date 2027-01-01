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

## Scope and limits

The frontmatter reader looks for a closing fence within 64 KiB after the opening line and limits YAML to depth 32, 8192 nodes and 64 aliases. It rejects duplicate or reserved mapping keys, non-scalar keys, cyclic aliases and unknown fields inside effects, budgets and sandbox selections. Deadlines accept positive whole milliseconds or whole units from milliseconds through weeks. A legacy budget deadline is validated and discarded. At least one actual budget ceiling must remain.

These APIs produce metadata. They do not load TypeScript or Vibe modules, compile an executable flow graph, invoke a model, provision a sandbox or enforce the declared runtime policy.
