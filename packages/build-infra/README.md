# Build infrastructure

`build-infra` is the offline Blood port of the stage, state and cache contracts
in `@smthrs/build-infra`. Add `Dep { name: "build-infra" }` to a workspace
package. Use `smithers.build_infra` with no manifest capabilities. All inputs
come from Blood values or explicit effects.

## Plan a stage and publish once

This example uses a synthetic stage, one local cache and a fixed clock. The
comparison test compiles it as part of a separate consumer and calls `proof`.

```blood
namespace infra_example;

pub fn proof() -> bool fails { smithers.build_infra.Error } {
    let config = smithers.build_infra.Config { user: "sample", read_namespace_prefix: "team/" }
    let plan = smithers.build_infra.deployment(config, ["--dry-run", "--cache-only"], [])?
    if plan.invocation.stage != "dev_sample" || plan.sandbox.is_some() { return false }
    let state = smithers.build_infra.CacheState.new()
    provide { smithers.build_infra.Millis.Fixed(100), smithers.build_infra.Cache.Memory(state) } {
        let claim = smithers.build_infra.Cache.transition("job", .Acquire, "attempt-1")?
        if claim.state != .Owned { return false }
        let publication = smithers.build_infra.ActionCachePublication {
            body: "payload", result_json: "1",
            cobuild_fence: .Some(smithers.build_infra.CobuildFence { cobuild_id: "job", owner: "attempt-1" }),
        }
        let first = smithers.build_infra.Cache.put("step", publication)?
        let replay = smithers.build_infra.Cache.put("step", publication)?
        let done = smithers.build_infra.Cache.transition("job", .Finish, "attempt-1")?
        first == .Inserted && replay == .Identical && done.state == .Finished &&
            smithers.build_infra.Cache.get("step")? == .Some("payload")
    }
}
```

## Stage and state contracts

* `invocation_of(args, config)` applies the wrapper's stage and flag rules.
  The default is `dev_<user>`, then `dev_<username>`, then `dev_unknown`.
  `deployment(config, args, stage_entries)` takes the entries directly
  under the selected stage, including `SandboxWorker.json` if present.
  `prod`, `vibelang` and stages with an existing sandbox require the exact
  `--allow-destroy=<stage>` acknowledgement to plan destruction. A
  cache-only update of a stage with a sandbox is refused.
* The result includes the stage object key, worker routes, budgets, metrics,
  sandbox sizes, database migration path and bucket lifecycle. Resource names
  stand for bindings. `alchemy_args` records the wrapper's forwarded arguments,
  including unrecognized flags. Treat these as display data only.
* `render_snapshot` sorts paths by UTF-16 code unit. `stage_snapshots` splits a
  shared snapshot by its first path component. `plan_migration(objects)`
  compares every existing stage and backup byte for byte before reporting
  which objects would need creating. Supply exact object bodies in a map.
  `plan_restoration(objects)` previews rollback, omits absent copies and
  refuses to discard any stage changed since the split.
  `refuse_shared_state` blocks an unsplit snapshot or unpublished changes.
* `restore_plan(local, body)` takes a complete `StateTree` of relative JSON
  files, directories, preserved entries (`kept`) and symbolic links. It
  rejects links and collisions, schedules old state files for removal and
  lists directories displaced by incoming files in child-first order. It
  preserves unrelated entries. An empty snapshot still removes local state
  files. A missing observation must not be substituted with an empty one.
* `preview(directory, config, args, local, stage_body, shared, unpublished)`
  combines the restore and deployment checks under a `LocalState` claim,
  released on both success and failure. `LocalState.Memory` takes absolute
  directory paths mapped to `LocalDirectory` observations. Supply resolved
  paths, database occupancy and a sequence of marker observations. Only a
  known-gone occupant or a vanished marker allows a second attempt. Claims
  in one provider share a mutex and a generation. Releasing an old claim
  cannot unlock a newer claim. The directory must already exist.

All refusals are typed `Error` values with a `code` and `message`. Snapshot
validation additionally rejects duplicate JSON members, malformed surrogates
and inputs over 8 MiB. Relative paths allow up to 4,096 bytes and 128
components. Alias detection uses Unicode NFC and full uppercase folding with
an explicit sharp S mapping. Rare mappings can differ from JavaScript's
normalization sequence and filesystem-specific rules.

## Cache and co-build behavior

`CacheState.new()` supports deterministic traces with explicit server times in
milliseconds. The `Cache.Memory` layer takes a copy of the initial state. It
serializes transitions and fenced publication in one shared cache and obtains
time through `Millis`. Supply nondecreasing safe integer timestamps. Allocate
a distinct owner per attempt. The same owner may renew a live lease, but
cannot revive its own expired row. After a row is pruned there is no history
to distinguish a reused owner.

| Operation | Behavior |
| --- | --- |
| `transition` | 30 s lease, 10 s renew hint, busy delay capped at 2 s, 1 h terminal TTL. Repeating a matching final preserves the original expiry. |
| `put` | A supplied fence requires a live matching lease. The first accepted body wins. Equal `result_json` text returns `Identical`, differing text returns `Conflict`. |
| `delete` and `quarantine` | Optional run ID and event sequence protect deletion. A quarantine tombstone blocks reads and writes even if its delete fence misses. |
| Retention | Writes refresh the timestamp, reads refresh after one day. Entry pruning uses a strict cutoff, lease pruning an inclusive cutoff bounded by the clock. A zero time budget still allows one 500-row batch. |
| `ContentStore.Memory` | Opaque caller keys, first-writer bytes and ordered, deduplicated membership. |

Use `CacheState.new(true)` to model the database's additional opportunistic
cleanup of up to 16 old leases after a fresh acquisition, with 60 s grace.
The default matches the upstream memory store. For explicit sweeps use
`prune_stale_entries` or `prune_expired_cobuild_leases` with a caller-chosen
cutoff. The caller decides when to repeat a sweep reporting `backlog`.

## Reproduce the checks

Run from the Blood workspace with Blood 0.0.30. The reference test additionally
needs Python 3.10+, Bun, a local Smithers Git checkout containing
`ab9230be5db134584945d7306f01fb7b9ed36cc0` and a local Effect 4.1.1 package.
Set `SMITHERS` to that checkout.

```sh
blood lint packages/build-infra/src
blood test --guard --engine native --all-reaching packages/build-infra/src
blood test --asan --engine native --all-reaching packages/build-infra/src
python3 packages/build-infra/test/reference.py "$SMITHERS" "$SMITHERS/node_modules"
```

The reference runner extracts selected declarations at the pinned revision,
substitutes synthetic resources and process observations, and compares a
separately built Blood consumer against 253 invocation/resource cases, 126
restores, 10 splits, 16 migration plans, 16 rollbacks, 31 ownership races and 1,305 store
operations. Native tests also exercise quarantine, retention, clock limits,
generation-safe release, generated stages and generated lease histories.

This package never deploys, opens state files, queries process liveness,
reads credentials, contacts services or starts Workers. It provides no
cross-process locks, durable storage, remote sync, HTTP handling or content
authentication. Tests model D1-specific cleanup and quarantine locally.
No cloud account, deployment program or online resource is needed.
