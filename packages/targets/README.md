# Native target selection and ordering

`targets.graph` accepts typed declarations from a trusted host. A `Node` names an action and its ordered dependency labels. The graph package has no filesystem, environment or process capabilities. See the [build session](../build/README.md) for a concrete consumer.

## Planning

1. `validate_work_list(nodes)` checks duplicate labels, case collisions, missing targets, self-edges, repeated dependencies and cycles. Its `WorkList` exposes a stable Kahn order and the reverse adjacency map. Cycle diagnostics list every stalled target, including downstream actions, in UTF-16 code-unit order.
2. `plan(nodes, .Some(selection))` validates all declarations and returns `Closure { roots, order, edges }`. The root union keeps first selection. Traversal follows declared dependency order, emits each action once in postorder and emits an edge from prerequisite to consumer when the prerequisite returns. With no selection, every declaration is a root in input order.
3. `merge_closure(nodes, roots)` traverses winning execution views after a verb merge. Only reachable edges must resolve. The [plan merger](../build/src/graph.blood) also checks per-plan duplicates, conflicting views and inconsistent equal-key declarations.

A declaration is a canonical absolute label such as `//:check` or `//api/v1:check`. Target keys follow `[A-Za-z_][A-Za-z0-9._-]*`. The selector parser normalizes current-package separators and rejects traversal. As a safety restriction the package path cannot contain ASCII controls or a colon. The index is built from declared nodes, so it cannot describe an empty package.

| Selection | Roots |
| --- | --- |
| `:test` | The current package's named target |
| `//api` | The explicit `//api:default` target |
| `//api:*` | Every declared target in that package |
| `//api/...` | That package and its descendants |
| `//api/...:test` | Only targets named `test` in that subtree |
| `//...` | All targets |

Each wildcard follows the reference package-file ordering and then the sorted target keys. A bare subtree may contribute no roots. A missing named target or empty final plan refuses the request. The host supplies a preauthorized inventory for one verb and platform. This API does not discover packages or apply host, lifecycle or visibility policies.

## Scheduling hints

Call `work.remaining_chain_durations(durations)` on the validated work list. A missing, negative or non-finite duration contributes zero. An unmeasured prerequisite inherits the longest dependent path. The sum saturates at the largest finite double. With no positive timing data the result is `.None`.

`select_ordinary_index(ready, exclusive, priority, remaining)` returns an index into the caller's ready queue or `-1` if there is no ordinary action. Pass an empty priority map when scores are unavailable. Finite predictive priority wins first, then longest remaining path, then the earlier position. The caller must release work only after its prerequisites settle and drain ordinary work before starting an exclusive action alone. These functions have no dispatch authority.

Both traversal and critical-path calculations use explicit storage instead of recursive calls. Validation and postorder take linear graph work plus label comparisons. Wildcard selection sorts the index once, then scans it per wildcard. No arbitrary declaration count limit is imposed. The host must bound the size of its trusted inventory.

## Reference checks

The pure oracles use Smithers revision `ab9230be5db134584945d7306f01fb7b9ed36cc0` under `packages/smithers/build/build-cli/src`. The comparison used Bun 1.4.5 with just the pure bodies of `Label.parse`, `PackageIndex.resolve`, `Executor.validateWorkList`, `Executor.mergePlans`, `internal/Text.byCodeUnit` and `internal/ScheduleOrder`. No repository package loader, build action or test suite is required to produce the expected projections.

* [Graph tests](src/graph_tests.blood) generate 37 graphs. For size `n` from 1 through 37, declare `//:n<i>` in decreasing index order. Each node depends on ascending indices `0 <= j < i` satisfying `(7*i + 11*j + 3*n) % 13 < 4`. Select roots at indices `n-1`, `floor(n/2)`, and `0`. Hash the compact JSON array of tuples `[validated.order, merged.roots, merged.targets.map(t => t.label), merged.edges.map(e => [e.from, e.to])]` using SHA-256. The reference digest is `26ce76bcec602936b7f7cb2b7c0bc1f3d8a8284e4b2b714fbdad6b444192a220`.
* [Scheduling tests](src/schedule_tests.blood) cover the upstream diamond, an overflow, and 5,000 chained targets. The choice oracle enumerates all 128 exclusive masks for seven ready labels. For each mask it records four indices in order, with neither hint, only priority, only chain, and both. SHA-256 over the compact JSON array of those rows is `c5fed86c2e3bef9f92d618ce818635fde19ccb2076ea5ce737ac08c1579165c8`.

From the Blood workspace root, run the native checks including affected consumers.

```sh
blood check packages/targets/src/*.blood packages/build/src/*.blood packages/build-cli/src/*.blood
blood lint packages/targets/src/*.blood packages/build/src/*.blood packages/build-cli/src/*.blood
blood test --all-reaching --guard --engine native packages/targets/src/*.blood packages/build/src/*.blood packages/build-cli/src/*.blood
```
