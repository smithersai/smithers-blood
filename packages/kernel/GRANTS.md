# In-memory grants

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
ceiling. Events are audit output. This provider does not persist, replay,
or independently verify approvals, resolve symlinks or intercept host calls.
