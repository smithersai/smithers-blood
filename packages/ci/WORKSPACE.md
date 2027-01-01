# Predicting workspace checks

Use `smithers-ci predictive` to scope a check when you have a verified base and a complete current snapshot. Supply both sides of renames and all changed paths, including removals. The command reads one JSON object from standard input. It never opens the named files, runs scripts or contacts a task runner.

This is advisory. An implicit dependency can fall outside the manifest graph. A selection supplies no verification, proof, cache hit or permission to advance a safe head.

| Result | Runner action |
| --- | --- |
| `{"scope":"all"}` | Run the full check without filters. |
| `{"scope":"skip"}` | Do not start the check. An empty argument list can mean “run everything.” |
| `{"scope":"packages","packages":["app","lib"]}` | Filter the requested script to these workspace names. |
| `{"scope":"files","files":["a.ts","src/b.ts"]}` | Pass these paths as separate arguments after the runner's end-of-options marker. |

Both filtered results are nonempty, deduplicated and sorted in JavaScript UTF-16 code-unit order. Preserve arguments literally, including spaces and leading hyphens.

## Package scripts

Save this request as `workspace.json`. The values of `files` are **manifest text**, keyed by repository-relative path. Include the root and every workspace manifest. The selector cannot detect a manifest silently omitted by its caller.

```json
{
  "script": "typecheck",
  "changed": ["packages/lib/src/removed.ts"],
  "exclude": ["**/*.md"],
  "files": {
    "package.json": "{\"workspaces\":[\"packages/*\"]}",
    "packages/lib/package.json": "{\"name\":\"lib\",\"scripts\":{\"typecheck\":\"tsc\"}}",
    "packages/app/package.json": "{\"name\":\"app\",\"dependencies\":{\"lib\":\"workspace:*\"},\"scripts\":{\"typecheck\":\"tsc\"}}",
    "packages/docs/package.json": "{\"name\":\"docs\",\"scripts\":{\"typecheck\":\"tsc\"}}"
  }
}
```

Running `smithers-ci predictive packages < workspace.json` returns `{"scope":"packages","packages":["app","lib"]}`. The deleted file still belongs to `lib`, and `app` declares a dependency on `lib`.

The root may declare `workspaces` as an array or as an object with a `packages` array. The nearest matching parent directory owns a change. Traversal follows dependencies, development dependencies, peers and optional dependencies, even through cycles and packages without the requested script. Only packages with that script enter the filter. If every script would run, the result is `all`. No affected scripts yields `skip`.

An empty script name, unknown ownership, malformed participating manifests, invalid or duplicate package names, unsupported workspace declarations and ambiguous local links widen to `all`. The root glob grammar allows ASCII letters, digits, `_`, `@`, `*`, `.`, `/` and `-`. Local references beginning with `file:`, `link:`, `portal:` or a dot, and path or alias forms of `workspace:`, cannot establish a safe dependency edge.

## File-local checks

Save this request as `changes.json`. Here `files` is a list of current paths.

```json
{
  "files": ["a.ts", "src/b.ts", "docs/notes.md"],
  "changed": ["src/b.ts", "docs/notes.md", "a.ts", "src/b.ts"],
  "include": ["**/*.{ts,tsx}"],
  "invalidate": ["eslint.config.*", "rules/**"],
  "exclude": ["**/*.md"]
}
```

Running `smithers-ci predictive files < changes.json` returns `{"scope":"files","files":["a.ts","src/b.ts"]}`. An eligible deleted path or an input outside `include` widens to `all`. A path matching `invalidate` always widens, even if it matches `exclude`. Use this mode only for independent checks.

Both modes check shared inputs before optional exclusions. A manifest, supported lockfile, package-manager configuration, Turbo configuration or TypeScript/JavaScript compiler configuration anywhere in the change set widens to `all`. So do absolute paths, empty components, dot segments, backslashes, NUL and drive prefixes. Only exclude files already known to be irrelevant. If no changes remain, the result is `skip`.

[Declaration globs](../targets/src/glob.blood) are anchored and case-sensitive. `*` stays inside a segment. A whole `**` segment consumes zero or more directories. Brace alternatives such as `{js,cjs}` work in include, exclude and invalidation lists. Question marks are literal. The matcher merges partial matches at brace boundaries so a chain of alternatives never expands into an exponential list.

## Blood API and transport limits

The pure functions in [ci.predictive](src/predictive) need no capabilities. They take borrowed collections. Both accept an optional final `exclude: Vec<str>` defaulting to `[]`.

- `select_workspace_checks(files: Map<str, str>, changed: Vec<str>, script: str, exclude)` returns `WorkspaceCheckSelection` with `.All`, `.Skip` or `.Packages { packages }`. Encode the result with `workspace_check_json`.
- `select_check_files(files: Set<str>, changed: Vec<str>, include: Vec<str>, invalidate: Vec<str>, exclude)` returns `CheckFileSelection` with `.All`, `.Skip` or `.Files { files }`. Encode with `check_files_json`.

The CLI rejects malformed, ambiguous or oversized input with exit code 2. Its limit is 8 MiB of UTF-8 JSON. For valid requests it returns `all` if the weight of `changed` times the weight of the request globs exceeds 134217728. Count one plus the UTF-8 byte length of every string, including repeats. Count `exclude` in both modes and also `include` and `invalidate` in file mode. Direct Blood callers supply their own input budgets.

## Reproduce the comparison

The [offline oracle](test/predictive/reference.ts) checks the source hashes from [Smithers ef605cd073](https://github.com/smithersai/smithers/blob/ef605cd073b22db0fbc68ac7dff7d3cc7aedf911/packages/ci/src/predictive/WorkspaceChecks.ts). It runs the original in-memory assertions and adds generated dependency graphs, path boundaries and glob cases. Point `SMITHERS` at a local copy of that revision and run from the Blood repository root with Blood 0.0.30 and Bun.

```sh
set -eu
oracle=packages/ci/src/predictive/oracle_$$.blood
trap 'rm -f "$oracle"' EXIT
bun packages/ci/test/predictive/reference.ts "$SMITHERS" > "$oracle"
blood --frozen check --all-errors packages/targets/src packages/ci/src/predictive
blood --frozen lint packages/targets/src packages/ci/src/predictive
blood --frozen test --guard --engine native packages/targets/src packages/ci/src/predictive
blood --frozen test --asan --engine native packages/targets/src packages/ci/src/predictive
```

The generated tests compare 255 package responses and 89 file responses byte for byte, plus 11,130 glob results. Use `--jsonl` after `"$SMITHERS"` to emit the 344 synthetic CLI examples instead. The built-in Blood tests run without the reference checkout.

Test an installed binary with the [CLI cases](../../test/predictive_e2e.py). Pass the oracle output as a second argument to check every selection against Smithers.

```sh
bun --no-install --no-env-file packages/ci/test/predictive/reference.ts "$SMITHERS" --jsonl > selections.jsonl
python3 -B test/predictive_e2e.py dist/smithers-ci selections.jsonl
```

### Two OpenCode changes

The [OpenCode comparison](test/predictive/opencode.py) reads the pinned commits and first parents from a local Git object store. It builds both input formats in memory and compares the installed Blood CLI with the digest-checked Smithers selectors. The check runs without a worktree for OpenCode. It never loads project code or runs package scripts.

```sh
python3 -B packages/ci/test/predictive/opencode.py "$OPENCODE" "$SMITHERS" dist/smithers-ci > selections.json
```

| OpenCode merge | Regular files | Manifests | Package typecheck | TypeScript file check | Blood file check |
| --- | ---: | ---: | --- | --- | --- |
| [#77775](https://github.com/anomalyco/opencode/commit/025b02e3367c01a4de32f6bcf8242af75e1123e2) | 18,303 | 41 | 17 packages | 3 files | Skip |
| [#77922](https://github.com/anomalyco/opencode/commit/773da6773e0afe1ce06f5c46f338efd1a74a910d) | 18,510 | 41 | All | Skip | 2 files |

The example file checks ignore documentation and the other language. Typecheck has no exclusions. The report includes the exact policies, input digests, selected arguments, binary digest and reference revision. All six rows of evidence describe proposed scopes. Run and verify the actual checks independently.
