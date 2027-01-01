# Repository targets for Blood

`repo-targets` expands trusted Blood declarations, computes source closures, evaluates import policy and reports runtime import cycles. Its only dependency is `targets`. It declares no capabilities. Pass an immutable inventory and any compiler facts through the API. The package never reads a checkout, starts a command, calls a model or installs dependencies.

## Declare and select targets

Add `Dep { name: "repo-targets" }` to the caller’s `package.blood`. The public namespace is `smithers.repo_targets`. The following example is a complete test inside a caller’s namespace. The consumer check below compiles both examples as a separate package with `caps: []`.

```blood
test "a package reads its declared workspace dependency" {
    let ws = smithers.repo_targets.workspace_from(["packages/*"], [
        smithers.repo_targets.Source {
            path: "packages/web/package.json",
            text: r#"{"name":"web","dependencies":{"ui":"workspace:*"}}"#,
        },
        smithers.repo_targets.Source { path: "packages/ui/package.json", text: r#"{"name":"ui"}"# },
        smithers.repo_targets.Source { path: "packages/ui/src/index.ts", text: "" },
    ])?
    let package = smithers.repo_targets.build_and_check_typescript_package(
        ws, smithers.repo_targets.Options { cwd: "packages/web", test_timeout_ms: .Some(60000) },
    )?
    let selected = package.plan_for([":test"])?
    assert std.text.join(selected.order, " ") ==
        "//packages/web:sources-packages-ui //packages/web:lib //packages/web:test"
    assert package.find("test") is .Some(row) && row.rule == .Vitest
}
```

`workspace_from(patterns, files)` takes the package patterns as Blood strings and regular repository files as `Source` records. Only selected manifests need text for discovery. Omit links. The paths of all other files matter for existence checks. Membership supports overlapping and negative patterns and ignores dependency directories. For a workspace whose membership was already expanded, call `workspace(members)` instead. Construct a typed `Member` directly or use `member(dir, manifest, paths)` with package-relative paths.

* `workspace_sources` follows the owner’s dev, runtime, optional and peer dependencies. Transitive edges come from runtime, optional and peer dependencies. Source groups follow package directory order. The key assignment reserves every base name before allocating collision suffixes.
* `test_sources(ws, cwd, imports)` returns only the additional closure. It rejects the current package, unknown names and names already reached. Pass the returned groups as the fourth build argument and their labels in `Options.test_deps`, using `label(cwd, group.key)`. Library and typecheck inputs then stay independent of test-only files.
* `build_and_check_typescript_package(ws, options, dependencies, groups)` models the pinned TypeScript macro and its accumulated `provide` dependencies. The last two arguments default to empty. `reads: .None` derives workspace reads if the owner exists, while `.Some([])` clears them. Each `Declaration` records a key, rule, constructor attributes and ordered dependency labels. Inspect `std.json.encode(package)` for the complete expansion.
* `PackageTargets.nodes()` projects those declarations into `targets.graph`. References keep first occurrence when building edges. `plan_for(selectors, siblings)` accepts optional external nodes and delegates label checks, cycle rejection and stable postorder to the existing planner. A missing external dependency is an error. Selection supplies the order only. No target has run.

| Key | Expansion and dependencies |
| --- | --- |
| `lib` | Dual-format TsBuild with build inputs, provided dependencies and reads |
| `check` | Typecheck against the test config with the library, dependencies, reads and `check_deps` |
| `test` | Vitest by default, an exclusive Suite for named parts, or NodeTest for a program |
| `testParts.<key>` | Independently selectable Vitest declaration. Explicit empty fields clear inherited fields. A custom program leaves the parts available |
| `bunTest` | BunSuite with shared support and the ordinary test dependency closure |
| `bench` | VitestBench or NodeBench, with reads and benchmark dependencies only |
| `lint` and `fmt` | EsLint reads the workspace sources, Dprint stands alone |
| `docs` and `docsFiles` | DocsParity depends on check and test only when examples are declared. The filegroup declares docs, README and manifest |
| `circular` | NodeTest with the guard and module inputs, or the caller’s explicit script |

## Check import evidence

The rule engine consumes the same module references, names, members, unnamed uses and calls as the pinned `ImportAnalysis.ts`. Supply a complete analysis for every scoped file from one compiler snapshot. This example injects a recorded result. A real host must parse the provided source and honor the reference-analysis flag.

```blood
priv layer Fixture: smithers.repo_targets.Analyzer {
    fn analyze(source: smithers.repo_targets.Source, include_references: bool)
        -> smithers.repo_targets.Analysis fails { smithers.repo_targets.Error } {
        assert source.text == "import 'node:fs'" && !include_references
        let module = smithers.repo_targets.ModuleReference {
            line: 1, form: .Import, specifier: "node:fs", type_only: false,
            names: [], members: [], unnamed: [],
        }
        smithers.repo_targets.Analysis { references: [move module], calls: [] }
    }
}

test "a library must receive its host operations through a service" {
    let rule = smithers.repo_targets.ImportRule {
        kind: .ForbidHostModules, files: .Some(["src/**"]), because: "Keep library code portable.",
    }
    let source = smithers.repo_targets.Source { path: "src/ui.ts", text: "import 'node:fs'" }
    provide { Fixture } {
        let outcome = smithers.repo_targets.run_imports("packages/ui", [move rule], [move source])?
        assert outcome.exit_code == 1 && outcome.output.contains("packages/ui/src/ui.ts:1")
    }
}
```

`list_sources` filters a package-relative regular-file inventory. `run_imports` validates every rule and file scope before using `Analyzer` once per scoped source. `check_imports` accepts precomputed `Evidence`. Empty scopes, unavailable analysis, and missing function-reference data fail explicitly. All five kinds retain their diagnostic text, source locations, ordering and `because`. Use `decode_rules` for JSON at a trusted tooling boundary and `import_rules` to construct the corresponding NodeTest declaration.

For circular imports, supply a `Program` with the compiler’s ordered file list, resolved imports, nested package roots and formatted diagnostics. Use package-relative POSIX paths and spell an outside path with leading `../`. `module_graph` drops dependency directories and nested packages. A specifier stays a runtime edge if any occurrence loads at runtime. `circular` uses iterative DFS in declaration order, and `cycle_report` closes each path. `run_circular` asks the injected analyzer only for owned importers. It returns 0 for no cycles, 1 with cycle paths, or 2 with compiler diagnostics. A missing source or failed analyzer is a typed error.

## Structured review

`review_docs_against_code`, `review_jsdoc_against_code` and `review_tags_migrations_and_keys` preserve the upstream prompt, rubrics, diff base, anchored paths and glob exclusions, context, batch size and severity. `jev_rules` checks unique rule IDs, question limits and threshold range. `sdk_rules` returns the import rules, review questions and both declarations for the library, app-library, host and components roles. A deep-import exception needs a nonempty explanation and explicit `@smthrs/<name>` entries.

These outputs are inert. Historical engine and model strings reproduce the pinned constructor inputs. They grant no permission to launch a reviewer and convey no review verdict. A separate host must apply its current execution policy.

## Boundaries

* The native macro records constructor calls before runner defaults, tool resolution, sandboxing, cache calculation or executable selection. The package does not implement the external TypeScript build, VibeLang compiler, parser, coverage hooks, browser runners or publication scripts.
* Supply normalized workspace paths, distinct package names and files, and complete, trusted compiler facts. The host owns the association between a source snapshot and its facts. Missing source text cannot be reconstructed. A workspace change requires a new inventory.
* The matcher handles ordinary paths, `*`, `?`, `**`, brace alternatives and the leading negative extglob form used by the SDK. It rejects unsupported pattern syntax such as character classes and nested extglobs. It is a bounded subset of Node and tinyglobby matching. Bare host-module names follow Node 26.5.0, plus the upstream `node:` and `bun:` prefix checks.

## Verification

Run from the Blood 0.0.30 workspace root.

```sh
blood check --all-errors packages/repo-targets/src
blood lint packages/repo-targets/src
blood test --guard --engine native --all-reaching packages/repo-targets/src
blood test --asan --engine native --all-reaching packages/repo-targets/src
python3 packages/repo-targets/test/consumer.py
```

The optional offline oracle uses Smithers `ab9230be5db134584945d7306f01fb7b9ed36cc0`, Node 26.5.0, TypeScript 5.9.3, Madge 8.0.0, tinyglobby 0.2.17 and YAML 2.9.1. Pass local package directories with their existing dependencies. The first argument can be `-` to read a pinned Git archive on stdin.

```sh
bash packages/repo-targets/test/reference.sh "$SMITHERS_CHECKOUT" "$TYPESCRIPT_PACKAGE" \
  "$MADGE_PACKAGE" "$TINYGLOBBY_PACKAGE" "$YAML_PACKAGE"
```

The script regenerates the preset data and synthetic compiler fixture in a private directory, then compares twelve digests with the native suite. It uses the real pinned macros, workspace discovery, TypeScript analyzer, rule checker, guard and Madge cycle code. Recording constructors replace `@smthrs/targets`, and the synthetic project supplies resolved edges. The TypeScript parser never runs fixture imports. Native checks cover the other side of each digest, 83 generated graphs and a 5,000-node traversal.
