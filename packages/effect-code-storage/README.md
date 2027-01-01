# effect-code-storage

`smithers.code_storage` is the offline, read-only application layer of
`@smthrs/effect-code-storage` at Smithers `ab9230be5`. It turns modeled replies
into typed files, trees, commits, branches, tags and HEADs. It can also plan
a public import and interpret a receipt supplied by the caller.

The package requests zero host capabilities. Its only package dependency is
`canonical` for duplicate JSON member checks. All data comes from Blood
values supplied by the caller. There is no ambient configuration.

## Example

Add `Dep { name: "effect-code-storage" }` to a Blood package with `caps: []`.
The example plans an import, lists a complete synthetic tree one row at a
time and verifies the length of a binary file before reporting completion.

```blood
namespace storage_example;

test "plan and inspect a repository from supplied data" {
    let options = smithers.code_storage.CreateRepoOptions {
        name: "examples/widget",
        default_branch: .Some("main"),
        github: .Some(smithers.code_storage.GitHubUpstream { owner: "examples", name: "widget" }),
    }
    let plan = smithers.code_storage.plan_import(options)?
    assert plan.upstream is .Some(source) && source.access == "public"

    let main = smithers.code_storage.Snapshot {
        reference: "main",
        files: [
            smithers.code_storage.Blob { path: "src/raw", bytes: [255,0,4] },
            smithers.code_storage.Blob { path: "README", bytes: std.bytes.of_str("hello") },
        ],
    }
    let repo = smithers.code_storage.Repository {
        name: plan.repo_name.clone(), default_branch: "main", snapshots: [move main],
    }
    provide { smithers.code_storage.Source.Catalog([move repo]), smithers.code_storage.CodeStorage.Decoded } {
        let query = smithers.code_storage.ListFilesOptions { recursive: .Some(true), limit: .Some(1) }
        let limits = smithers.code_storage.Limits { max_pages: 2, max_rows: 2 }
        let tree = smithers.code_storage.all_files(plan.repo_name, query, limits)?
        assert tree.paths == ["README", "src/raw"] && tree.next_cursor.is_none()

        let path = smithers.code_storage.ReadFileOptions { path: "src/raw", max_bytes: 3 }
        let file = smithers.code_storage.CodeStorage.read_file(plan.repo_name, path)?
        assert file.bytes == [255,0,4]

        let requested = smithers.code_storage.StreamFileOptions { path: "src/raw" }
        let stream = smithers.code_storage.CodeStorage.stream_file(plan.repo_name, requested)?
        defer stream.close()
        let received: Vec<u8> = []
        while stream.next()? is .Some(chunk) { received.push_bytes(chunk.view_of()) }
        assert stream.verified() && stream.bytes_read() == 3 && received == file.bytes
    }
}
```

## Choosing the source

- `Source.Catalog` takes immutable synthetic repositories. Each is keyed by
  name and namespace. Snapshots are keyed by exact reference within that
  repository. Provide a snapshot for each branch, tag or ID you want to read.
  Snapshot history is already ordered. A commit's `changed` paths support
  path filtering. The fixture layer does no ancestry traversal or ref
  resolution. Tags use the default namespace.
- `Source.Recorded` takes exact `Recording { repo, query, answer }` values.
  Matching includes all query options, including absent versus explicit
  defaults and opaque cursors. The same query may be replayed. Missing and
  ambiguous keys fail. Buffered and streamed reads share the same file
  query because the byte cap is local to the buffered reader.
- `query.parameters()` returns the plain text fields for a modeled read.
  It retains explicit false, zero and empty strings. A supplied default
  namespace yields `ephemeral: "false"` and an absent namespace omits the
  field. These values have no endpoint or executable interpretation.
- Implement `Source.read(repo, query)` to supply another in-memory source.
  Bind it alongside `CodeStorage.Decoded`. The service validates the
  repository and byte limit before requesting data. A typed `Error`
  propagates directly. A returned `Answer` carries recorded byte chunks,
  selected metadata, a status, and an optional interruption after the
  last chunk.

For a single modeled answer, use `files_page`, `commits_page`,
`branches_page`, `tags_page`, `created_repo`, `file_contents` or `download`
without installing a layer. `text_answer` is a convenience for JSON fixtures.
The import plan only describes a body. A supplied `created_repo` receipt
reports `created` only for status 201. Neither establishes that a repository
exists.

## Read contracts

| Surface | Behavior |
| --- | --- |
| Listings | Preserve the returned ref, row order and original UTF-8 byte count, including whitespace and a leading signature. Reject malformed metadata, invalid dates, all-zero or malformed stored IDs and broken continuations. |
| Paging | Each page ignores a valid unused cursor when `has_more` is false. Otherwise the next cursor is required and must differ from the request. The four `all_*` functions additionally reject cursor cycles, enforce caller budgets and reject changes to a tree's reported ref. |
| Catalog | Paths sort by JavaScript UTF-16 order. Other lists preserve input order. A canonical decimal offset pages through the selection. The default page holds 1,000 paths or 20 other records. A nonempty path selects itself or matching descendants at a directory boundary. Recursive file selection defaults to true. Flat selection only returns supplied files at that level. |
| Files | Require status 200 without a range. A declared identity length above the preview cap reports its size immediately. Otherwise the first excess byte fails the preview. An interrupted body or an identity-length mismatch at EOF also fails. A blob identifier is opaque metadata. |
| Streaming | A linear `Download` has one reader. Use `defer stream.close()` for ownership cleanup. `release()` discards an unopened reply once and leaves an active reader alone. `cancel()` stops a partial read. `next()` after a terminal outcome fails with `transport`. Only normal, length-checked EOF sets `verified()`. The reader owns its streaming budget. |
| HEAD and refs | `head(answer)` and `ref_value(answer, wanted)` check status and media type. `advertised_head(chunks)` and `listed_ref(chunks, wanted)` accept only packet bytes, assuming the enclosing successful reply was checked. They stop at the first decisive packet and preserve non-ASCII names. |
| Errors | `Error` carries the operation, code and optional status, retry delay, size and safe unknown identifier. `message()` excludes the reply body. `is_transient` provides the storage retry predicate. No retry runs automatically. Supply `Answer.now_ms` for a date-based delay. The default clock value is zero. |

The per-reply budgets are 8 MiB for JSON, 16 KiB for diagnostic bodies,
64 KiB for HEAD and 1 MiB for a ref listing. Walks default to 128 pages,
100,000 records and 32 MiB of reply data. These bounds apply to processing
data already present in memory. They do not limit how much data the caller
chooses to construct.

## Boundaries

This port omits live transports, repository mutation and synchronization,
Git command generation, service identity, provider administration,
telemetry registries and resource scopes over external handles. Neither a
returned object ID nor a successful read proves external provenance. A
modeled transfer exposes its count and outcome directly. The application
uses one typed error with an operation discriminator across both readers.

The client deliberately rejects duplicate JSON members, malformed Unicode,
excessive nesting and overflowing uncompressed lengths. Retry dates accept
HTTP date forms with valid weekday and calendar fields. Other JavaScript
date formats and delays outside the exact integer range are unsupported.
The catalog models explicit snapshots and synthetic cursor positions. Its
strict cursor checks, path filters and paged commit history are local
fixture rules. A recorded source preserves arbitrary server cursors and
server-defined listings.

## Verification

From the workspace root with Blood 0.0.30 and LLVM 23 configured for the
native sanitizer, run the following checks.

```sh
blood check --all-errors packages/effect-code-storage
blood lint packages/effect-code-storage
blood test --engine native --guard --all-reaching packages/effect-code-storage
blood test --engine native --asan --all-reaching packages/effect-code-storage
blood test --engine native --guard --seeds 0:128 -k "generated boundaries" packages/effect-code-storage
python3 packages/effect-code-storage/test/consumer.py
```

The final command builds the first Blood example in a temporary workspace
as a separate zero-capability consumer. It runs the example under both
guard and AddressSanitizer.

The optional independent comparison needs a local Smithers checkout
containing revision `ab9230be5db134584945d7306f01fb7b9ed36cc0`, Bun 1.4.5
and a local Effect 4.1.1 distribution. Provide absolute paths in
`SMITHERS` and `EFFECT_INDEX`, with the latter pointing to Effect's
`dist/index.js`.

```sh
suite=packages/effect-code-storage/test
tmp=$(mktemp -d)
trap 'rm -f "$tmp/oracle.ts" && rmdir "$tmp"' EXIT
python3 "$suite/reference.py" "$SMITHERS" --effect "$EFFECT_INDEX" > "$tmp/oracle.ts"
bun --no-install --no-env-file "$tmp/oracle.ts" | python3 "$suite/consumer.py" --oracle
```

The emitter selects source ranges from the pinned schemas, readers,
projection expressions, stream ownership functions and synthetic fixture
pages. The harness substitutes in-memory streams, a fixed clock and
counter sinks. It never loads the full client. The comparator supplies
only the synthetic inputs to a separate native executable and compares
the resulting JSON structurally against the TypeScript output. Its
1,319 cases cover 72 import choices, 560 projected reads and errors,
341 packet streams, 60 catalog pages, 96 transfer lifecycles, 114
status and media combinations and 76 query projections.
