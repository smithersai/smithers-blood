# Smithers Blood

This is an experiment to rewrite the non-UI parts of Smithers in Anomaly's Blood. It targets Smithers revision `22e35152` and uses the existing port inventory to track scope. [Smithers source](https://github.com/smithersai/smithers/tree/22e35152356d4d1a9f46e8e93a26be620af7a1a6) · [Port inventory](https://github.com/smithersai/smithers-zig/blob/13f59ceaa09bf93155c110406efd59b457b342ad/PORTING.md)

The first slice is an offline Control flow catalog. `catalog replay` reads recorded flow pages from standard input, follows opaque cursors, bounds the catalog, preserves input schemas, filters reserved flows, and shows the public fields of discovery warnings. Blood's `Control` service separates the catalog reader from the replay adapter. Standard input, output, and map seeding also use injected services.

## Build and try it

Install Blood 0.0.19 and Clang 16 or newer. The initial targets are macOS arm64 and Linux x86-64. [Blood release notes and downloads](https://github.com/anomalyco/blood/releases/tag/v0.0.19)

```sh
mkdir -p dist
blood check
blood lint
blood build smithers.main -o dist/smithers-blood
dist/smithers-blood ls --flow-root ./flows --json
printf '%s\n' '[{"page":{"_tag":"flows","items":[{"flowId":"hello","description":"Example flow"}]}}]' \
  | dist/smithers-blood catalog replay
```

`catalog replay` takes a JSON array of records. Omit `cursor` on the initial record. Put the prior page's `nextCursor` in the record for its continuation. Input order is independent of cursor order.

Local listing reads path-named Markdown entries through open directory descriptors. It reads bounded metadata, preserves nested flow names and the Markdown input schema, and reports root-level, duplicate-entry, unreadable, and oversized inputs. The scanner skips symlink entries. Module entries preserve discovery precedence and currently produce a diagnostic. The explicit directory replaces project source resolution for now. Featured projections, full metadata diagnostics, and module descriptor extraction remain open.

## Rehearse a workflow plan

`smithers-blood plan rehearse` reads a compiled plan projection and prints the start and settlement trace. It runs the Blood admission policy and dependency coordinator on a virtual clock. Virtual durations are optional and default to one millisecond per node, aligned with the persisted plan order. The input uses the Smithers `planId`, `flow`, `nodes`, `kind`, `priority`, and `dependsOn` fields. Rehearsal simulates successful settlements and skips digest validation and execution. Completions at the same virtual time settle in plan order, with a fresh admission pass after each settlement.

```sh
printf '%s\n' '{"plan":{"planId":"demo","flow":"demo","nodes":[{"id":"compile","kind":"step","priority":0,"dependsOn":[]},{"id":"verify","kind":"step","priority":0,"dependsOn":["compile"]}]},"concurrency":{"steps":1}}' \
  | dist/smithers-blood plan rehearse
```

`smithers-blood plan admit` accepts the ready candidates, active permit counts, and optional concurrency limits. It follows the pinned Smithers policy for exact priority plus age, plan-order ties, saturation, and the separate agent cap. The graph coordinator verifies dependencies and cycles before admitting any node. At the CLI boundary, malformed numeric fields fail JSON validation with `InvalidInput`.

## Verify

```sh
blood test
blood test -k 'budget agrees with checked addition' --fuzz 10000
blood test -k 'frontmatter recognizes generated fence boundaries' --fuzz 10000
blood test -k 'admission agrees with independent eligible-candidate selection' --fuzz 10000
python3 test/catalog_e2e.py dist/smithers-blood
python3 test/discovery_e2e.py dist/smithers-blood
python3 test/scheduling_e2e.py dist/smithers-blood
lean -DwarningAsError=true verify/CatalogBudget.lean
lean -DwarningAsError=true verify/DiscoveryBounds.lean
lean -DwarningAsError=true verify/Scheduling.lean
```

The Lean 4.35.0 proof models `reserve` in `src/catalog.blood`. Each successful step consumes one entry and charges the serialized value's byte length plus one. The proof covers one step, intermediate `u64` additions, and any finite sequence of admitted entries. The seeded Blood test compares the production function with checked addition, including overflowing sums. The model assumes the byte count passed to `reserve` is correct. The replay codec preserves raw JSON spans for schemas and warning causes, so its byte counts can differ from JavaScript's reserialization of those values. The proof covers the budget transitions.

`DiscoveryBounds.lean` models the depth guard in the directory walker, cursor bounds in the fence scanner, and EOF admission for a capped prefix. Native tests exercise those guards against a real filesystem, including an exact-length frontmatter document, a capped look-alike, an oversized entry, symlinks, and a FIFO. The proof assumes valid decoded UTF-8 and the operating system's descriptor semantics.

`Scheduling.lean` models the guards and arithmetic in `decide` and the dependency counter in `Graph.settle`. It proves permit bounds, the agent subset invariant, saturation and exact score arithmetic, and the last-dependency condition. It assumes that the input limits and scores passed validation and that the coordinator applies each predecessor settlement once. The coordinator tests check those refusals and compare native admission and trace output with independent reference implementations.

## Switching from Smithers JS

Before considering a switch, the Blood CLI needs to run the same workflows against representative Smithers projects, with compatible outputs, durable state, interruption, retries, and recovery. Code Mode needs an operating-system sandbox around compilation and execution. Linux and macOS verification, a reversible migration rehearsal, and an independent Fable review of the release candidate are part of that decision. The current port covers catalog replay, local Markdown listing, and admission and dependency scheduling for plan rehearsal. Remote Control, workflow execution, storage, and sandboxed Blood Code Mode remain open. Blood 0.0.19 is pre-alpha. Live authenticated transports will need a production-approved TLS implementation. [Blood release notes](https://github.com/anomalyco/blood/releases/tag/v0.0.19)
