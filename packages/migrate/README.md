# Offline Smithers migration inspection

Depend on `migrate` and call `smithers.migrate` with an immutable snapshot. The library inventories Smithers 0.x usage, orders migration units, identifies decisions that need an operator and renders the 1.0 migration report. It has no capabilities. The caller supplies paths, source text, optional historical database evidence and time.

## Use the CLI

The [native command and snapshot format](../smthrs/README.md) expose `smithers.migrate.render_plan(input, markdown)`. The same bounded JSON input yields a validated 1.0 report or its Markdown rendering. This interface takes explicit project files. Use the typed snapshot API below when a host also has database evidence.

## Inspect a small project

The example includes a legacy task that permits an operator to take over a running step. Smithers 1.0 has no equivalent. A plan reports the blocked unit even though its process exit code is zero.

```blood
let snapshot = smithers.migrate.Snapshot {
    root: "/demo",
    files: [
        smithers.migrate.File {
            path: "package.json",
            contents: r#"{"dependencies":{"smthrs":"0.35.0"}}"#,
        },
        smithers.migrate.File {
            path: ".smithers/workflows/review.tsx",
            contents: "import {Task} from 'smthrs'\nexport default <Task id='review' hijack/>",
        },
    ],
}
let scan = smithers.migrate.survey(snapshot)?
let table = smithers.migrate.catalog()
let report = smithers.migrate.to_report(table, scan, .Plan, "2027-01-01T00:00:00Z")
assert report.exit_code == 0
assert report.units[1].id == "workflow:review" && report.units[1].status == .Blocked
assert report.unsupported[0].construct == "Task"
let wire = smithers.migrate.to_json(report)?
let saved = smithers.migrate.load_report(wire)?
let gate = smithers.migrate.GateOptions { mode: .Apply }
assert (try smithers.migrate.evaluate_report(saved, gate)) is .Err(
    smithers.migrate.Error { code: "unsafe-blocked", .. })
assert smithers.migrate.to_markdown(saved).contains("workflow:review")
```

## Choose an entry point

- `survey(snapshot, options, report_dir)` checks the proposed directory layout before returning a scan. Both arguments after the snapshot are optional. Use normalized POSIX roots, project-relative file paths, and ASCII output directory names. It checks report ownership, reserved names and overlaps with legacy state, including SQLite sidecars. The defaults are `.smithers/flows` and `.smithers-migrate`.
- `scan(snapshot, options)` provides the lower-level snapshot path. `inspect(table, snapshot)` separates detection from `plan(table, inspection, options)`. A host with a TypeScript compiler can supply its own `Inspection` with a `ProjectDetection`, resolved relative and MDX imports, inventory sites, lockfiles, command evidence and a `RunStateSummary`.
- Reuse `catalog()` across lookups. `rows`, `by_construct`, `by_import`, `classify_with_reason` and `decisions` use the pinned mapping table. Direct names take precedence over subpaths. An uncatalogued inventory entry stays unsafe in its unit. Decisions merge occurrences, keep the highest severity and deduplicate individual reasons in UTF-16 order.
- Units run from dependencies through dependency-ordered legacy workflows and integrations to the final project changes. The first workflow to reach a shared component, library or prompt claims it. Cycles become notes on every participant. Duplicate targets fail before filtering. `Options.units` selects known IDs without changing global inventory or scanner decisions. `verify_commands` describes candidate argument vectors. This library never starts those programs.
- `to_report` creates a plan, scan or application **preview**. `with_unit` replaces a supplied unit result in its original position or appends a new unit. `finalize` recomputes follow-ups and exit status. Failure takes precedence with 1. An application preview with blocked units or unacknowledged state returns 3. Other outcomes return 0. `evaluate_report` separately checks incomplete scans, legacy state and unsafe constructs, in that order. An acknowledgment or explicit waiver changes gate behavior only. No file is modified.
- `to_json` and `to_markdown` preserve the pinned tool name, version, row ordering, formatting and final newline. `load_report` accepts a finalized v1 report up to 2 MiB. It checks unique members, the typed schema, unit IDs, aggregate fields and run-state consistency. A report is evidence supplied by its caller, with no authenticity guarantee. Recheck the gate against fresh evidence before acting. The package makes no assertion that a recorded checkpoint was taken or restored.

## State and trust boundaries

`StateEvidence` accepts read-only database snapshots, external path findings, backend markers, directory totals and gateway files. Supply `Snapshot.now` in milliseconds when runs are present. The default live window is ten minutes, inclusive. Finished, failed, cancelled and continued runs count toward history. Other runs with a missing or old heartbeat are parked. A database file or orphaned standard sidecar without a read-only snapshot blocks the preview. Even history alone requires acknowledgment. The 1.0 runtime cannot resume 0.x runs. Report reload preserves operator decisions and checkpoint metadata only.

Treat a snapshot as untrusted text. Supply only the files you intend to inspect, exclude private values at the host, and mark inaccessible entries `unreadable`. No code opens, follows, writes, restores, imports or executes a snapshot path. Provide project-relative paths after checking real paths and symbolic links in the host. Script scanning records matched markers only. A report can still contain supplied paths, versions, command output, decision text or restore instructions. Hosts must bound and redact command tails before providing them. Review reports locally, render Markdown with an appropriate sanitizer and never evaluate text from a report.

## Coverage and limits

The reference is `packages/smithers/migrate` at `ab9230be5db134584945d7306f01fb7b9ed36cc0`. All 437 mapping rows and 778 alias lookups come from the pinned facade and mapping modules. A row's rule describes the original migration destination. This package emits no transformed source, installs no dependencies and calls no model, shell, VCS, SQLite engine or network service.

The snapshot inspector handles literal manifests, JSONC TypeScript options, common lockfile and script names, static named and namespace imports, direct factory destructuring, relative links, literal JSX properties, spread escalation, agent constructors, context members and selected prompt and backend markers. Its lexer measures one-based UTF-16 columns. It is a conservative subset of the TypeScript 7 scanner. Complex re-exports, shadowing, computed or escaped bindings, wrappers, dynamic loading, regexes, arbitrary JSX or MDX expressions, lockfile contents, repository commands and full configuration inference require a host projection. Some gaps produce `incomplete-scan` warnings. Others can escape lexical detection. A clean result alone cannot establish completeness. Source-dependent rewrites that require schema inference, child wiring, CLI parsing or generated snippets remain guided. Zod and prompt rewrite hints, filesystem discovery, database reads, project mutation, checkpoint creation and service-based verification are outside this package.

The source path accepts up to 4,096 files, 32 MiB of inspected text, 1,024 source modules, 512 workflows, 4,096 local import edges, 1,024 integration hits and 16,384 captured constructs. Files beyond 12 directories, files over 8 MiB, unresolved relative imports and truncated token streams carry incomplete evidence. Each source has a 65,536 token budget and a 512-byte identifier limit. A separate unit budget bounds repeated command and integration evidence. A host using the typed `Inspection` entry point owns its input bounds and completeness.

## Reproduce

From the Blood workspace root, using Blood 0.0.30 and a compatible Clang for AddressSanitizer, run

```sh
blood check --all-errors packages/migrate/src
blood lint packages/migrate/src
blood test --guard --engine native --all-reaching packages/migrate/src
blood test --asan --engine native --all-reaching packages/migrate/src
python3 packages/migrate/test/consumer.py
```

The consumer builds the first example under both guards in a separate zero-capability package. For a fresh reference comparison, provide a trusted local Smithers Git checkout containing the pinned commit, Effect 4.1.1 and the TypeScript 7.0.2 package with its platform binary. Use Node 26 with built-in TypeScript support.

```sh
bash packages/migrate/test/reference.sh "$SMITHERS" "$EFFECT" "$TYPESCRIPT_7"
```

The script reads the pinned Git archive, checks the generated Blood catalog and compares every printed digest with a Blood test. It needs no install or project access. The reference scanner uses a synthetic Effect filesystem and a supplied SQLite read adapter. The tests compare full JSON and Markdown plans and failed-checkpoint reports, settings for 90 report cases, 241 workflow graphs, 1,311 classifications, 88 generated JSX sites, package decisions, run-state boundaries and script markers.
