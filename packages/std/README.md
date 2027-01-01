# Read-only standard tools

`smithers.std` implements the local `read`, `ls`, `glob` and `grep` flows from [@smthrs/std at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/std). The package has no dependencies or capabilities. The caller chooses a file provider and a search peer. The included providers operate on an immutable in-memory tree. No machine files, commands, network requests, credentials or model calls are involved.

Use `Dep { name: "smithers-std" }` in a consuming `package.blood`. The directory is `packages/std` and the Blood namespace is `smithers.std`. Blood 0.0.30 already mounts `std` for its standard library. In an isolated copy, changing only this package's manifest name to `std` and running `blood check --all-errors packages/std/src` reproduces `error: package 'std' is already mounted from the backing store`.

Keep the package under `packages/std` in the workspace. A top-level `std/` directory can also shadow Blood’s standard library. The [standalone consumer](test/consumer.py) builds the example below in a clean workspace with no capabilities.

## Run a search

The [executable consumer](src/consumer_tests.blood) exercises all four typed functions and the JSON boundary from a separate namespace.

```blood
let repo = smithers.std.tree([
    smithers.std.text_file("src/tool.ts", "export function show() {\n  return \"hello\"\n}\n"),
    smithers.std.text_file("test/tool.ts", "show()\n"),
    smithers.std.text_file(".gitignore", "test/\n"),
])?
provide { smithers.std.Files.Memory(repo), smithers.std.Search.Portable } {
    let result = smithers.std.grep(smithers.std.GrepInput {
        pattern: "HELLO", ignore_case: .Some(true),
    })?
    assert result.matches.len() == 1
    assert result.matches[0].line == 2
    assert result.matches[0].symbol is .Some(owner) && owner.name == "show"
}
```

Names in the following table are relative to `smithers.std`.

| Call | Required service | Result |
| --- | --- | --- |
| `read(PageInput)` | `Files` | Raw page text with one-based start and end lines, total lines, truncation and notice. CR bytes are retained. |
| `ls(PageInput)` | `Files` | Directories first with trailing slashes, then files. Each group is in UTF-16 code-unit order. |
| `glob(GlobInput)` | `Search` | Sorted paths, full count and any truncation or empty-result notice. |
| `grep(GrepInput)` | `Search` | Grouped matches or file names, searched and binary counts, optional literal retry and notice. |
| `invoke(name, raw)` | `Files` and `Search` | A JSON result string. The input object uses the upstream camelCase field names. Unknown tools, duplicate fields, explicit nulls and invalid page bounds fail. |

Failures use `StdError` with a stable `Code`, message and optional path. `Tool.declaration()` exposes the original activity, presentation, description, capability and effect envelope. `Tool.effects_for(path)` narrows read or listing effects to the supplied path, and search effects to the supplied root's subtree. Use `"."` for the default search root. These declarations describe intended access. The host enforces all permissions.

## Bind a host or a peer

`tree(files, directories)` accepts `File { path, bytes }` records and optional empty directories. `text_file` supplies UTF-8 bytes. Inventory paths must be normalized. Absolute and relative paths share a single virtual POSIX root. Directory entries preserve insertion order before tool-specific sorting. The tree rejects duplicate file identities, file and directory collisions, NULs and parent traversal above its root.

A custom [Files provider](src/files.blood) supplies `stat`, `list`, bounded `bytes` and `record`. `Tree.stat`, `Tree.list` and `Tree.bytes` are reusable delegates. A provider must confine every operation, including parent lookups for missing-file hints, and return only authorized names and safe diagnostic text. Report links as `Kind.Link`. Search avoids opening link entries, including linked ignore files. A successful `read` sends the complete original bytes to `record` even for a one-line page. The memory provider has no mutation history. A version-aware host can record its own per-session preconditions or reject a changed read. For optional versioned edits, see [Write, Edit and ApplyPatch](EDITING.md). These require a separate mutation service.

`Search.Portable` implements the normalized peer contract using `Files`. `Search.Bounded(limits)` lets the host lower the line or symbol-source limits. `Search.None` reports `ProviderUnavailable`. Custom peers accept `GrepQuery` and `GlobQuery`. The public handlers normalize and validate before dispatch. Only `grep` retries a metacharacter expression that produced no hits as literal text. Peer failures propagate unchanged.

### Matching and limits

* `validate_pattern`, `compile_pattern`, `Pattern.matches` and `is_contract_rejection` cover the Smithers Ripgrep ASCII v1 expression subset. A bounded Thompson machine handles groups, alternatives, anchors, classes and repetition without backtracking. Printable ASCII patterns are limited to 4,096 bytes, nesting to 128 groups, counts to 1,000 and programs to 8,192 states. An unmodified case-sensitive literal uses a substring search.
* `validate_glob`, `canonical_glob`, `matches_glob`, `included_by_globs`, `searched` and `unsatisfiable_notice` cover root-relative patterns and diagnostics. A single `?` consumes one UTF-8 byte. Slash-free globs match basenames, `/` anchors at the root, and `**` crosses directories. Brace expansion is capped at 256. The last matching ordered include or exclude wins.
* Search uses root-scoped and nested `.gitignore` files. A directory pruned by an exclusion cannot contribute its own rules. `noIgnore` leaves hidden-file policy and fixed skips in place. An explicitly named file bypasses glob filtering. An explicitly named directory can itself be a normally skipped directory.
* Read uses a 64 MiB file ceiling, 2,000 lines by default, 2,000 Unicode scalars per line and a 60,000-byte page budget. Listing and glob output stop at 1,000 entries. Grep returns up to 200 hits with previews of up to 500 bytes. It counts later hits, retains one extra hit for boundary ownership and assigns overlapping context to the nearest match, preferring the earlier match on ties. CR splits matching segments, while LF determines line numbers.
* The portable peer consumes one bounded byte snapshot per file. This synchronous implementation has no streaming transport, scheduler yields, native ripgrep process or remote peer. Long lines are checked independently of chunk boundaries, in UTF-16 units, even before a final newline. A named binary or oversized line fails. Directory searches skip such files and count them. The default line ceiling is 8 Mi units and the symbol-source ceiling is 64 MiB. Symbol ranges are indentation-based hints.
* Additional local bounds include 128 MiB of inventory bytes, 65,536 supplied entries, 4,096-byte paths and glob expressions, 1 MiB per ignore file or JSON request, 262,144 traversal entries, separate 262,144-state pools for globs and ignore rules, and 65,536 returned context rows. Oversized inputs can therefore fail earlier than the TypeScript implementation. Diagnostic wording for malformed regexes follows the pinned Bun engine.

## Reproduce the comparison

From the workspace root with Blood 0.0.30, run

```sh
blood check --all-errors packages/std/src
blood lint packages/std/src
python3 -B packages/std/test/consumer.py
blood test --guard --engine native --all-reaching packages/std/src
blood test --asan --engine native --all-reaching packages/std/src
```

For independent reference generation, supply a trusted upstream checkout containing the pinned commit, Bun and the installed directory of Effect 4.1.1. The [reference script](test/reference.sh) extracts the required upstream sources to a temporary directory and runs the real TypeScript handlers and portable peer on a virtual filesystem. It does not install dependencies.

```sh
bash packages/std/test/reference.sh "$SMITHERS" "$EFFECT"
```

The script checks 22 SHA-256 hashes of serialized fixtures against the expectations exercised by the native tests. They include 41 public calls, four declarations, six original deterministic plans, 180 portable replies, 40 regex diagnostics, 4,176 expression decisions, 612 glob decisions, 20 glob diagnostics and 360 ignore decisions. The [native conformance module](src/conformance.blood) exposes `plan`, `materialize`, `run`, `compare` and `report` for comparing two injected peers on the same plan. Failed calls compare by code, as in the original. Generated plans accept up to 512 files and 512 calls per tool.
