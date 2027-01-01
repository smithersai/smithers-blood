# Trusted local build graph

`smithers.build` plans and runs explicitly declared, standalone `Bun.Test` checks. The [target graph](../targets/README.md) is pure Blood. The host owns the Bun installation, process environment, temporary directory, checkout and optional private cache. Only give this runner trusted code. Copying files into a temporary directory provides no OS isolation.

## Example

Use an open `smithers.build.Session` and trusted Blood declarations. Paths in `files` and `data` stay relative to the workspace root, including for a target whose label names a package.

```blood
let checks: Vec<targets.bun.Test> = [
    targets.bun.Test {
        label: "//api:test", dependencies: ["//:schema"],
        files: ["./api/contract.test.ts"], data: ["api/contract.test.ts"], args: [],
    },
    targets.bun.Test {
        label: "//:schema", files: ["./schema.test.ts"], data: ["schema.test.ts"], args: [],
    },
]
let selected = targets.graph.Selection { patterns: ["//api/...:test"] }
let preview = session.plan_graph(checks, selected)?
```

The roots contain `//api:test`. The targets list `//:schema` first. Only an explicit `session.run_graph(checks, selected)?` executes the closure. The existing `plan(checks)` and `run(checks)` select every declaration in caller order and still place prerequisites before consumers. With multiple patterns the plan keeps the first in `pattern` and exposes all in `patterns`. The existing CLI still selects its compiled checks and requires `--run`.

## Checks and outcomes

* Validation covers the whole declaration graph before any target file is read. Unknown named selectors, an empty final selection, duplicate labels or edges, missing dependencies and cycles refuse the operation. Disconnected valid targets need no files on disk. Dependencies use canonical absolute labels.
* Each target stages only its own declared data. A dependency orders work and contributes to the action key. It does not export a filesystem or grant the consumer access to its files. The existing per-file limit is 4 MiB of UTF-8 data. Explicitly declare every test input.
* Leaves retain their prior JSON and v2 keys. A consumer key hashes a versioned tuple of its own key and ordered pairs of prerequisite labels and resolved keys. Changes propagate transitively. The runner takes fresh snapshots on each call and checks all selected keys and the runtime again before writing cache entries.
* A failed or skipped prerequisite blocks the consumer **before** the cache lookup. The receipt marks the consumer `skipped`, names its first unsatisfied dependency in `blockedBy`, and continues independent work. Only a stable complete set of actual passes or exact success records can make the receipt green. The host still runs at most one target at a time.
* `merge_plans` combines descriptive verb plans by execution key. Lint prevails over a conflicting writing view. Equal views collapse, conflicting non-lint views refuse, and a conflicting pair of lint views also refuses. Roots and warnings retain first appearance. Rebuilding the closure from the winners prunes dependencies of losing views. For safety, duplicate labels inside one plan, inconsistent metadata on an equal key and an empty merged selection also refuse. No method accepts a serialized plan as permission to execute.

This package covers trusted standalone Bun tests. It has no repository declaration loader, output-producing rules, shell adapter, hosted cache, speculative execution or parallel scheduler. The tests use an in-memory filesystem and a controlled callback for dispatch. They never launch user tests. The [target graph notes](../targets/README.md) give the reference revision and verification commands.
