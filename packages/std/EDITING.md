# Write, Edit and ApplyPatch

The optional editing tools in `smithers.std` use an injected `Mutations` service. A caller that provides only `Files` and `Search` retains the original read-only surface. The package is `smithers-std`, with no package dependencies or machine capabilities.

## Edit a virtual workspace

Use the same nonempty session ID for reads and mutations. Keep the workspace alive for the whole run. This [tested example](src/editing_consumer_tests.blood) uses a fresh, private tree.

```blood
let initial = smithers.std.tree([smithers.std.text_file("notes", "one\ntwo\n")])?
provide {
    smithers.std.Workspace.Memory(move initial),
    smithers.std.Files.Session("run-1"),
    smithers.std.Mutations.Session("run-1"),
} {
    let page = smithers.std.read(smithers.std.PageInput { path: "notes", limit: .Some(1) })?
    let edited = smithers.std.edit(smithers.std.EditInput {
        path: "notes", start_line: .Some(1), end_line: .Some(1),
        expect: .Some(page.content.clone()), new_string: "ONE",
    })?
    assert edited.hunk == "ONE\ntwo"
    let created = smithers.std.write(smithers.std.WriteInput { path: "log/today", content: "ok\n" })?
    assert created.created && created.bytes_written == 3
    let patch = "*** Begin Patch\n*** Update File: notes\n-two\n+TWO\n*** Delete File: log/today\n*** End Patch"
    let result = smithers.std.apply_patch(smithers.std.PatchInput { input: move patch })?
    assert result.modified == ["notes"] && result.deleted == ["log/today"]
    assert smithers.std.read(smithers.std.PageInput { path: "notes" })?.content == "ONE\nTWO"
}
```

| Typed call | Result |
| --- | --- |
| `write(WriteInput)` | Writes the entire supplied UTF-8 string, creates virtual parents and returns `path`, `bytesWritten` and `created`. Include a BOM in the string to write one. |
| `edit(EditInput)` | Replaces a unique literal, every non-overlapping literal with `replaceAll`, or an inclusive one-based `startLine` and `endLine` range. The optional `expect` guard compares exact bytes. The result reports the replacement count and the first edited hunk with two context lines. |
| `apply_patch(PatchInput)` | Parses the complete patch and validates all additions, updates, moves and deletions before committing once. Returns the grouped summary and affected paths. Moves count as a modification of the destination. |

Use snake_case field names in Blood and camelCase in tool JSON. `invoke_editing(name, raw)` accepts a JSON object for `write` or `edit` and the **raw patch text** for `apply_patch`. It returns an encoded result or a typed `StdError`. The existing `invoke` dispatches only read tools. `editing_tool(name)`, `EditingTool.declaration()` and `EditingTool.effects_for(path)` expose the upstream tool metadata. A declaration cannot grant filesystem access.

`parse_patch` and `patch_paths` handle the complete Codex patch format, with optional EOF wrappers and environment ID. The environment ID is metadata. The provider is chosen by the caller. `derive_new_contents` operates on decoded text with its initial BOM already removed. It tries exact, trailing whitespace, trimmed and punctuation-normalized matches in that order. Context keeps its original bytes and line endings, including mixed CRLF and LF. Edit and ApplyPatch restore the BOM. Line edits adapt replacement newlines to CRLF if every selected line ends in CR. Literal edits replace exactly the supplied text.

## Sessions and commit rules

The [session layers](src/mutation.blood) follow the [Smithers coding host ledger](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/.smithers/flows/coding/filesystem.ts). The session ID selects read history within the injected workspace. It provides no authentication.

* A successful `read`, even for a single line, records the SHA-256 digest of all original bytes. Listing, search, failed reads and internal mutation reads confer no authority. An existing file needs a current read or a successful prior mutation by the same session. Missing paths may be created.
* Every touched path participates, including both ends of a move and each file to delete. Changes to another session’s base produce `stale_read` with `path`, `base_digest` and `current_digest`. The ledger uses `unread` for an unseen existing file and `absent` for a missing one. Re-read changed files before retrying.
* [Workspace.Memory](src/mutation_memory.blood) checks every path again under one lock, constructs the complete replacement tree privately, then publishes it and advances only the writer’s ledger. A refused batch leaves the tree and history untouched. A per-path generation also rejects a prepared edit after intervening writes restore the exact original bytes. A new workspace starts with no inherited read history.
* To inject a different host, implement `Mutations.prepare(targets)` and `commit(bases, changes)`. Prepare must enforce authority, capture all bases in target order and include bytes only where requested. Snapshots include canonical identity, kind, generation and SHA-256 digest or `absent`. Commit must compare all captured bases, authorize the exact change set, and return only after the full batch settles. A deletion has `content: .None`. A move writes the destination with `metadata_from` and removes the source. Pair that provider with a `Files.record` implementation sharing its read ledger. Host failures propagate without automatic retries.

## Scope and limits

The memory provider uses the virtual POSIX root of `Tree`. It has no links, permissions, persistent storage, runtime process, language server or host files. It preserves empty directories. It does not emulate a daemon or a physical lower-level writer that can fail after applying a prefix. No LSP errors are returned. The parser consumes complete patches and provides no incremental streaming API.

The coding host limits each commit to 256 changes and 1,048,576 aggregate bytes of new content, including BOM and inserted line endings. Deletions consume a change and zero content bytes. A move consumes two changes. The typed postimage limit is independent of patch headers. Additional local bounds include 1 MiB per JSON request, 8 MiB per patch, 262,144 rows when splitting text, 64 MiB per source read and the [inventory limits](README.md). Repeated context searches have a work budget of 512 MiB per update, counting each visited line’s bytes plus 16. Context alignment uses a table of at most 4,194,304 cells, retaining only the common prefix and suffix beyond that limit as in the reference.

## Offline verification

The [differential test](src/editing_reference_tests.blood) compares seven SHA-256 digests of compact JSON generated by [the upstream tools](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/std) and the actual coding host ledger. It covers declarations, 22 parsing cases, 1,176 patch updates, 462 edits with postimages, 12 session outcomes, a ten-call workflow and its ordered mutation batches. The [oracle](test/edit_reference.ts) supplies only an in-memory byte map and a synthetic mutation provider. It never invokes the installed daemon or any language server.

From the repository root, use Blood 0.0.30. The optional reference check requires a trusted original Smithers checkout containing commit `ab9230be5db134584945d7306f01fb7b9ed36cc0`, Bun 1.4.5 and an existing installation of Effect 4.1.1. It extracts the pinned sources in a temporary directory and installs nothing.

```sh
blood check --all-errors packages/std/src
blood lint packages/std/src
blood test --guard --engine native --all-reaching packages/std/src
blood test --asan --engine native --all-reaching packages/std/src
bash packages/std/test/edit_reference.sh /path/to/smithers /path/to/node_modules/effect
```
