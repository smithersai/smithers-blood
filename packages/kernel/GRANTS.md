# Permission grants

Use `smithers.capability.CapabilitySet.from_patterns` for a union of patterns.
`from_groups` requires one match per group. No groups means unrestricted,
and an empty group denies everything. `intersect` only narrows a set. `allows`
tests an exact capability and `within` proves conservative pattern containment.
Sets hold at most 64 groups and 1,024 patterns. Constructors sort, deduplicate
and own their inputs. `snapshot` returns a copy.

Prepare `smithers.grants.Options` with an absolute POSIX workspace root, a run ID,
optional plan digest, configured rules and a root ceiling. Pass it through
`StoreConfig.prepare` and provide `GrantStore.Memory(move config)`. The layer
needs no host capabilities. Each operation intersects the supplied ceiling
with the root. Pass `CapabilitySet.unrestricted()` to use the root alone.

- `evaluate(request, ceiling)` previews allow, ask or deny without allocating a request.
- `check(request, ceiling)` succeeds only for allow. A denial fails with
  `PermissionDenied`. An ask fails with `PermissionRequired(PendingRequest)`.
  Attended stores queue that request for an explicit reply. Unattended stores
  return the same error without queueing. No fiber waits for a reply.
- `list(ceiling)` returns visible pending requests. `reply(id, resolution, pattern, ceiling)`
  consumes a visible request once and returns a `GrantEvent`. Invalid replies
  leave it pending. Once and deny only decide that request. Run requires a plan
  digest and retains the request's original ceiling. Remembered installs an
  approver-authorized pattern for this store's lifetime. Configured denials win.
- `grant_envelope(digest, scope, patterns, ceiling)` installs up to 256 exact-action
  patterns atomically. Empty and duplicate envelopes return `.None`. A new
  envelope returns `.Some(event)`. The store limits pending requests and total
  rules to 1,024 each, and emitted JSON events to 256 KiB.
- `close()` drops pending requests and grants. Further operations fail closed.

Keep `GrantStore` with the trusted approver. Supply consumers only
`smithers.permission.Permission.Grants(move ceiling)` for a read-only view of
live decisions. It cannot issue approvals or widen the captured ceiling.
A dispatcher must check the decision before performing the operation.

`std.json.encode(event)` emits the tagged grant shape, including the run v2
ceiling. The memory provider drops events on close. Neither provider resolves
symlinks, authenticates an operator or intercepts host calls.

## Restore grants from SQLite

Use the opt-in [kernel-sqlite](../kernel-sqlite) package for a durable approver.
`kernel` keeps its empty capability list and has no native bindings.
The adapter runs against the existing Smithers journal schema. Give the host
`kernel`, `kernel-sqlite`, `engine-store`, `capability` and `database` dependencies.
Allow FFI for the SQLite packages. See [the consumer tests](../kernel-sqlite/src/grant_journal_tests.blood)
for a complete host with migrations, fixed time, typed approvals and a restart.

Run `smithers.migrations.run(path, .Engine)?` during explicit database setup.
Use a trusted absolute path and keep a dedicated policy run ID for each
workspace. Never expose the ledger or direct database access to a client.
The host provides `std.Unsafe`, `smithers.sqlite.Native`, `std.mem.Arena`,
`std.sys.Fs` and `std.sys.Clock`. After setup, a host in `smithers.grants`
can restore and evaluate a request as follows.

```blood
let config = StoreConfig.prepare(Options {
    workspace_root: "/workspace", run_id: "build-27",
    plan_digest: .Some("plan-27"), attended: false,
})?
provide { GrantLedger.Sqlite(path.clone()) } {
    let saved = restore(move config, "workspace-policy", "my-host/grants")?
    provide { GrantStore.Journal(move saved) } {
        let all = smithers.capability.CapabilitySet.unrestricted()
        let request = smithers.capability.Capability { action: "fs:read", resource: "docs/guide" }
        let decision = GrantStore.evaluate(request, all)?
        assert decision == .Ask
    }
}
```

The example assumes an empty ledger. To seed a reviewed envelope, pass
`.Some(InitialEnvelope { scope: .Run, patterns: move approved })` as the
fourth argument to `restore`. A durable signature binds the digest, scope
and sorted unique pattern names. Reordering a remembered envelope or
opening it on another run with the same plan does not append another event.

| Decision | Stream | What survives restart |
| --- | --- | --- |
| Once or deny | Operational run | Audit evidence only |
| Run | Operational run | Matching run and plan, narrowed by the original requesting ceiling |
| Run envelope | Operational run | Matching run and plan |
| Remembered or remembered envelope | Workspace policy run | Reviewed patterns across later runs and plans |

Only rows from the configured producer count. A root ceiling or configured
denial still wins after replay. Reclassification of a remembered write under
a different workspace root skips that grant. Run identities, policy identities
and producer IDs use the journal limit of 1,024 UTF-16 units. Run and policy
IDs must differ. The required plan digest has a 4,096-unit bound.

Approvals are staged privately. SQLite checks both stream positions inside
`BEGIN IMMEDIATE`, appends the typed event, then commits before the store
consumes a pending request or publishes authority. The separate unfenced
writer accepts only grant event types. Normal engine writes retain their run
owner checks. A conflicting writer, a compacted stream, a resource changed
by journal redaction or a failed database write yields `JournalFailed`.
Reopen after a conflict and inspect the latest history before deciding again.
Open stores do not subscribe to other writers. The database must stay trusted
and append-only. Do not compact either stream.

Replay checks pages of 64 events, refuses non-advancing cursors and validates
tag, event type, stream, scope, action and pattern. Legacy run v1 events
lack a ceiling and refuse restoration. Invalid records fail with
`InvalidResolution`. The 1,024-rule limit includes configured and replayed
rules. Envelope signatures have a separate limit of 1,024. Pending requests
never survive restart. There is no wall-clock expiry in this protocol.
