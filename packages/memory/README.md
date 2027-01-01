# Durable agent memory

`memory` ports a connected local subset of [@smthrs/memory at ab9230be5](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/memory) into `smithers.memory`. A Blood caller can remember a fact, correct a note, resume a conversation, and freeze the exact opening context for a run. Production uses Blood, the existing SQLite adapter and the host clock. It has no network capability or model dependency.

## Use the scoped handlers

Add `Dep { name: "memory", caps: [.Fs, .Clock], allow_ffi: true }` and `Dep { name: "database", allow_ffi: true }` to the native consumer. Use the workspace's FFI opt-in for SQLite. The host supplies a trusted path in a private directory, the policy and any provenance. A caller choosing its own policy would defeat namespace isolation.

The [executable example](src/usage_tests.blood) exercises the following pattern with a temporary database. Names below are relative to `smithers.memory`. In another namespace qualify them with `smithers.memory.`

```blood
provide { std.sys.SystemFs, std.sys.Clock.Live, smithers.sqlite.Native,
    std.Unsafe, std.mem.Arena, Time.Wall } {
    let db = connect(path, true)?
    defer smithers.sqlite.close(move db)?
    let policy: Option<Policy> = .Some(Policy { banks: ["flow-team"], max_tokens: 512 })
    let query = Query { query: "release" }
    provide { MemoryStore.Sqlite(path.clone()), Recall.Keyword(path.clone()) } {
        let written = remember(policy, Remember { bank: "team", key: "release", text: "cut 0.1.0" })?
        let results = recall(policy, query)?
        assert results.len() == 1 && results[0].key == written.key
    }
    let opening_input = SourceInput { lineage_id: "review", iteration: 0, query: move query }
    let snapshot = record_snapshot(db, policy, opening_input)?
    let prompt_section = render(snapshot.rows)
}
```

Use `connect(path, true)` **once** for exclusive creation with mode 0600. Use `connect(path)` to reopen the file and verify the schema. Both return a connection the caller must close. Keep its directory private and retain the database across restarts. Opening a new connection may fail if the directory or file is unavailable. Do not replace an existing file to recover from a failed open.

- Pass the same host-owned `Policy` to each delegated flow. Missing policy, empty allowlists and out-of-scope banks fail before the handler calls a service. `retain: .Some("never")` drops writes. `recall: .Some("none")` yields an empty answer. The handler blocks model-provided `source:` tags. Trusted writers can assign them directly.
- `team` and `flow-team` identify the same namespace. Explicit `agent-`, `user-` and `global-` prefixes select different lifetimes. Reads keep the first spelling of an alias. An empty query bank list uses the policy's banks.
- `MemoryStore` exposes the write operation needed by `remember`. `Recall` is the replaceable read service. The supplied layers reopen their database per call. The handlers validate before dispatch and cap results afterward. `Time.Fixed(ms)` makes expiration and retries deterministic in tests.

## Direct store operations

These functions borrow a SQLite connection and are for **trusted code**. They do not apply a flow policy. Composite writes acquire an immediate transaction and roll back on failure. Do not wrap them in another transaction.

| Operations | Behavior |
| --- | --- |
| `put_fact`, `get_fact`, `list_facts`, `delete_fact`, `delete_expired_facts` | Updates preserve creation time and replace the value, tags, provenance and TTL. Expiration is inclusive at the deadline. Search projects a string, an object's string `content` or the serialized JSON snapshot. Explicit tags take precedence over tags embedded in a legacy value. |
| `put_note`, `get_note`, `list_notes`, `set_note_status`, `supersede` | Note creation and all requested edges commit together. Retries compare text, tags, provenance and edge identities without undoing status changes. Only accepted superseders hide targets. Cycles, cross-namespace targets and changes to an accepted TODO are refused. |
| `create_thread`, `get_thread`, `list_threads`, `delete_thread` | Explicit thread IDs are local to a namespace. Repeating creation must match title and canonical metadata. |
| `append_message`, `append_message_once`, `list_messages`, `message_stats`, `count_messages`, `delete_messages`, `compact_messages` | Retrying without a timestamp returns the original timestamp. Conflicts name the first mismatched field. A cursor orders by time and binary ID. Compaction compares every source row before inserting a summary and removing just those sources. |
| `search_rows`, `keyword` | Exact identities, literal prefixes, status, tag expressions and single-kind cursors support raw reads. Keyword recall scans accepted notes and live facts in one read transaction, scores repeated normalized terms, and retains a bounded ranked prefix. |
| `read_rows`, `record_snapshot`, `of_rows`, `render` | Accepted primer notes precede keyword rows. Escaping and truncation preserve the outer fence and Unicode scalars. The digest covers rendered bytes. The recorder freezes the first successful result, including an empty one, per lineage and iteration. |

A recorded read checks the requested banks before reuse. Reusing an identity freezes its original content even when the query or byte limit changes. Assign another identity when changing authorization or presentation limits. A failed read or insert records nothing. A separate checksum covers record identity and hidden fields. It detects accidental damage and assumes trusted local storage. Snapshots and history persist in plaintext.

Handlers return `Error` with stable `code` and `path` fields. Direct operations also expose `smithers.sqlite.Error`, and `connect` can fail with `std.sys.IoError`. A failed read must not be treated as an empty answer.

## Limits and compatibility

The dedicated SQLite schema keeps scoped keys and a version marker. `initialize` refuses unknown layouts. It does not migrate or share an existing TypeScript store with FTS or vector indexes. There is no generated thread UUID, PostgreSQL, FTS, semantic retrieval, model evaluation, automatic policy decoration of flow graphs, background maintenance or async timeout. The recorder uses a SQLite transaction in place of a process cache. Run TTL collection and retention under host control.

- Handlers allow up to 16 banks of 128 UTF-16 units each. Remember keys allow 1,024 bytes. Text and queries allow 16 KiB. Each record permits 16 unique vocabulary tags. At most 16 filters are supported, each with depth 8 and 64 nodes.
- `max_tokens` means serialized JSON **bytes** in keyword recall. The default is 2,048 and the maximum is 65,536. Empty results are represented by `[]` even at zero. Opening context counts the escaped section separately, with a 16 KiB default and a 64 KiB maximum.
- Direct list calls default to 4,096 rows and cap accumulated encoded rows at 8 MiB. Raw record filters accept 64 identities. Individual SQLite text columns and saved snapshots cap at 1 MiB. Plain SQLite text excludes NUL. Stored JSON rejects duplicate keys, unpaired surrogates and values beyond the bounded decoder. Keywords use Bun-generated Unicode mappings together with the workspace NFC implementation.

## Verify

From the Blood workspace root, run the following with Blood 0.0.30 and SQLite 3.37 or newer.

```sh
blood check --all-errors packages/memory/src
blood lint packages/memory/src
blood test --guard --engine native --all-reaching packages/memory/src
blood test --asan --engine native --all-reaching packages/memory/src
```

The optional [reference harness](test/reference.ts) uses real Smithers `BunDatabase`, `DurableWriter`, `MemoryStore`, `Flows`, `RecallKeyword` and `Source` with a deterministic clock. It needs a local Smithers checkout containing the pinned commit, Bun 1.4.5 and an installed Effect 4.1.1. The script creates an isolated temporary source tree and uses Bun's no-install mode.

```sh
bash packages/memory/test/reference.sh /path/to/smithers /path/to/node_modules/effect
bun --no-install packages/memory/test/unicode.ts | cmp - packages/memory/src/unicode_ranges.blood
```

Seven independent ordered JSON traces cover 1,280 tag decisions, 512 byte budgets, 85 keyword queries, 43 search pages, 102 history observations, 201 rendered contexts with their digests and 7 JSON projections. The script compares their hashes against the native test expectations. Native tests build the same traces from Blood and verify each digest. The [Unicode table generator](test/unicode.ts) uses the runtime's normalization, lowercase and character classes. Unicode data is distributed under [LICENSE.unicode](../../LICENSE.unicode).
