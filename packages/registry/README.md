# Flow and skill registry

`registry` ports the discovery, declaration and measured-source parts of [@smthrs/registry at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/registry) into `smithers.registry`. Add `Dep { name: "registry" }` to a Blood consumer. The package requests zero capabilities. It accepts an inventory supplied by the host and never evaluates a flow, installs a pack, imports a module or invokes a model.

## Discover and approve a prompt

This excerpt uses names relative to `smithers.registry`. The [executable consumer](src/consumer_tests.blood) shows fully qualified names, separate catalog access and scoped file reads.

```blood
let inventory = tree([
    File {
        path: "/repo/.smithers/flows/review/flow.mdx",
        contents: "---\ndescription: Review a change\ncapabilities: []\nmetadata:\n  smithers.input.branch: main\n---\nReview [args.branch]",
    },
])?
let catalog = provide { Discovery.Memory(inventory) } {
    make_project("/repo")?
}
let disclosure = to_xml(catalog.visible())
let entry = catalog.get("review")?
let store = snapshots("/repo")?
let key = store.pin(inventory, entry)?
```

After the owner reviews and approves `key`, keep the approved value separately from the mutable source. Load by that exact value. Passing `.None` selects the current live declaration and bypasses snapshot lookup.

```blood
let body = catalog.load_body(inventory, "review", .Some(key.clone()), store)?
assert render_prompt(body, "topic")?.starts_with("Review topic\n")
```

For an unpinned preview use `catalog.run_prompt(inventory, "review")?`. It renders text. A module-backed entry fails with `NotPromptFlow`. Named inputs use `metadata.smithers.input.<name>` with a string default and `[args.<name>]` in the body. A plain argument sets the first input. A JSON object supplies declared names. Unknown inputs, undeclared placeholders and non-string values fail. Hidden flows remain directly addressable by trusted code.

For execution, pass an entry resolved against a trusted approval to the [core launch adapter](../core/README.md#launch-an-approved-registry-entry). This preserves the registry’s capability ceilings, invocation policy, measured source identity and named inputs across planning and [durable restart](../core/sqlite/README.md#resume-an-approved-registry-flow).

## Choose the narrowest service

| Interface | Contract |
| --- | --- |
| `Discovery.Memory(tree)` | Supplies `Discovery.scan(source)` to `make(config)`, `make_project(root, skills, packs)` and `catalog.refresh()`. A custom handler can implement the same service. |
| `Catalog.Fixed(catalog)` | Provides `list`, `visible`, `get`, `get_option` and `warnings` for a single metadata generation. Use `to_xml` for model disclosure. `to_entries` lists all supplied names and descriptions, including hidden entries. |
| `Bodies.Memory(catalog, inventory, store)` | Provides `load(name, expected)` and `prompt(name, args)`. Give this service only to consumers allowed to read bodies. |
| `LoadGuard.Measured(verified)` | Provides `read(path)` for the exact files captured by `catalog.resolve`, `verify` or `restore`. An unmeasured path fails with `UnmeasuredLoadError`. The service has no ambient filesystem access. |

`from_descriptors` builds a fixed catalog from trusted declarations. A scanned catalog replaces its generation only after every source and pack succeeds. Earlier sources win ordinary collisions. A system source cannot take a previously claimed name. A later ordinary source cannot displace a system name. Local packs precede installed packs in stable order, after host sources. `read_pack`, `decode_manifest`, `check_pack`, `pack_sources`, `merge_packs` and `pack_digest` expose the component operations. Every declared compatibility range is checked before the first pack scan.

`make_project` discovers `.smithers/flows` and warns on the retired `flows` root. It binds project, skill and default pack descriptors to the project lockfiles. Skill libraries use strict `SKILL.md` validation and require the skill name to match its directory. Project flows with omitted capabilities record the upstream wildcard. Skill libraries and packs default to none. These values describe requested authority. The host still owns every grant.

## Verification and recovery

* `declaration_digest` normalizes capability order and omits pack attribution. `execution_digest` binds the measured body, declared imports, authority, frontmatter, pack attribution and lockfile data, with workspace-relative paths. It omits activity and presentation hints. An unmeasured body has no execution digest.
* `Snapshots.pin` verifies the live source before retaining it. `Registry.resolve` checks live bytes and the approved identity on each request. If a matching snapshot is present it can recover an edited or removed entry. A wrong name, changed dependency lock, altered file or extra module invalidates restoration. `Verified.body` returns a prompt or the measured module path. A module path is metadata, never permission to open the current path again.
* For restart, encode `store.export_snapshot(key)`'s inner `Snapshot` using `std.json.encode`. Record `key` and `digest(encoded)` in trusted storage outside the supplied bytes. A new `snapshots(root)` can call `store.admit_bytes(inventory, key, storage_digest, encoded)?`. The storage address also binds absolute paths and display hints. Treat `admit` and `restore` as operations over trusted in-memory records. Always authenticate the addresses independently. The snapshot payload contains source, so protect it as private data.

## Boundaries

The host owns path resolution, real-file checks, symlink confinement, consistent reads, persistence and approval. Provide regular UTF-8 files under normalized absolute POSIX paths. A missing file is absent from the supplied world. A host must reject unreadable files rather than silently omitting them. This adapter has no filesystem crawler, URL loader, process-wide loader hooks, JS compiler, artifact store or binary lockfile reader. Its snapshot format stores measured source and differs from the TypeScript compiled artifact manifest.

Native discovery adds `flow.blood` ahead of the original order of `flow.ts`, `flow.vibe`, `flow.mdx` and `SKILL.md` in each directory. A mixed directory emits a warning. If the winning Blood file lacks a matching measured declaration, no other file in that directory can take its place. A skills-only source still considers only `SKILL.md`. Both in-memory and filesystem inventories use `entry_filename`. For modules, supply trusted `FlowDescriptor` values as the third argument to `tree`. A missing or stale declaration warns and suppresses that winner. The loader verifies every declared local helper. The host must supply the complete import list. Computed, duplicate, missing and escaping dependencies fail. The registry never inspects runtime import behavior. Body and helper reads are scoped only inside this service.

The inventory accepts 32,768 file and directory inputs, 64 MiB of file contents and 4,096 typed modules. Discovery stops after 32 directory segments. Entry files are limited to 4 MiB and metadata to 64 KiB. YAML conversion also bounds nodes, depth, scalar bytes and alias expansion. Malformed YAML messages omit parser excerpts. A verified closure holds at most 512 files and 16 MiB. The caller owns snapshot retention and must keep the store bounded. The typed declaration and JSON helpers operate within the workspace's canonical encoding limits.

## Reproduce the checks

From the workspace root with Blood 0.0.30 and the pinned dependencies available, run

```sh
blood check --all-errors packages/registry/src
blood lint packages/registry/src
blood test --guard --engine native --all-reaching packages/registry/src
blood test --asan --engine native --all-reaching packages/registry/src
```

The [offline reference](test/reference.sh) requires a trusted upstream checkout at the pinned revision, Bun and installed package directories for Effect 4.1.1, YAML 2.9.1 and @babel/parser 7.29.8. It extracts only the required sources into a temporary directory. No install step runs.

```sh
bash packages/registry/test/reference.sh "$SMITHERS" "$EFFECT" "$YAML" "$BABEL_PARSER"
```

The reference calls the original registry using its virtual filesystem and checks 15 hashes against native expectations. Coverage includes discovery and ordered warnings, 12 strict skill cases, 14 metadata cases, 676 ordered authority pairs, 23 deadline inputs, five lockfiles, error details, rendering, disclosure, pack digests and module identity. The pinned TypeScript declaration hasher rejects a nested `ModuleImport` class instance. The reference compares module execution with a measured helper and compares both hashes for a module without local helpers. Native declaration hashing accepts typed imports. The separate compatibility test uses the plugin package's upstream probe for 3,045 comparisons.
