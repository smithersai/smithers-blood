# Resume a plan recorded on another host

A host that resumes a workflow may have a different journal producer, a new checkout or a differently bundled copy of the same declaration. The [engine store](src/journal_plan.blood) distinguishes a moved declaration from a changed workflow. It uses the existing `smithers.journal.Journal` and `Appender` effects.

## Record and resume

1. Construct a `PlanRun` from the active run, its producer, the current revision and any fork origins already verified by the host. Give replay observers `replay_only: true`.
2. Call `record_plan(run, owner, prefix, payload)` with the same compiler-generated prefix on each host. The prefix excludes the page number. Supply the interpreter's initial plan payload, including its `graph`. SQLite verifies the owner before accepting a write.
3. Retain the returned `PlanBinding` for that walk. Use `binding.append(page, payload)` for subsequent pages starting at one. A return value of `.None` means the earlier build's pages already describe the plan.

The first page uses source sequence zero and content deduplication. The store searches the run's plan records in pages of 256. It prefers the current producer even if that entry appears later. Otherwise it keeps the earliest writer of this slot and excludes scheduler plans and replay observations. Only the current lineage or a verified fork origin can supply the saved revision. A later page retains the original producer but records the revision of the tree it actually describes.

## Decide whether a rebuild can resume

A compiler-supplied string digest identifies the entire graph. `plan_identity` compares that digest and the remaining header fields, ignoring graph layout and page count. Without a digest it compares the complete payload except for `graph.sourceRevision` and each node's immediate `declaredAt`. It preserves nested action fields, page count, edges and node order. The host is responsible for producing a trustworthy digest.

A conflicting write with equivalent identity preserves the earlier pages as a unit. Changed identity returns `PlanError.PlanChanged`. Lost ownership remains a journal failure. A binding cannot be used to change the recorded writer, run or owner. Fresh walks reread the journal instead of sharing a process-wide cache. The API does not register arbitrary TypeScript workflows or provision a remote journal.

## Reproduce

```sh
blood --frozen test --guard --engine native packages/engine-store -k 'plan identity ignores' -k 'plan slots prefer' -k 'plan resume keeps'
```

The [tests](src/journal_plan_tests.blood) cover relocated and nested metadata, foreign lineages, late producer matches, duplicates, lost ownership, changed plans and replay isolation using the native migrations and SQLite. The reference implementations are [EngineStore](https://github.com/smithersai/smithers/blob/766c75b6bad0ace505a472ca32d95787de6c62c8/packages/smithers/flows/engine-store/src/EngineStore.ts#L779-L922) and [NodeJournal](https://github.com/smithersai/smithers/blob/766c75b6bad0ace505a472ca32d95787de6c62c8/packages/smithers/flows/engine-store/src/internal/NodeJournal.ts#L315-L375).
