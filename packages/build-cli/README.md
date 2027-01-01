# Smithers Build for OpenCode utility tests

This example compiles eight standalone Bun test targets into a native Blood CLI. Each target declares its own utility module and matching test as inputs. [PACKAGE.config.blood](src/PACKAGE.config.blood) defines the target labels, arguments and data. [WORKSPACE.config.blood](src/WORKSPACE.config.blood) sets the Bun minimum version and the child environment. Edit these files and rebuild to change the configuration. The compiler reserves the filenames `package.blood` and `workspace.blood` for manifests.

## Build and run

Use Blood 0.0.30, Bun 1.4.0 or newer and Git. Build from the root of this repository.

```sh
blood pkg fetch
mkdir -p dist
blood build build_cli.main -o dist/smithers-build
builder="$PWD/dist/smithers-build"
```

Run the binary from the root of a trusted OpenCode checkout containing the eight pairs. The first command prints the plan and reads the Bun revision. Only `--run` launches the test files. The runner uses one worker.

```sh
cd /path/to/opencode
"$builder" check --json
"$builder" check --run --jobs 1 --json
"$builder" check --run --no-cache
```

The CLI writes a single JSON object to stdout and sends Bun output to stderr. Exit 0 means success, 1 means a failed test or stale run, and 2 indicates an invalid request, invalid input or host error. A failed test has status `failed`, so the number of executed targets is `counts.ran + counts.failed`.

## Inputs and cache

Each miss runs `bun --no-install test --only-failures ./packages/util/src/<name>.test.ts` in a new private directory containing the declared pair. The runner skips repository build scripts, manifests, dependencies and preloads. It rejects symlinks and reads at most 4 MiB of UTF-8 per file. Tests still have the host user's OS permissions. Use trusted test code, a trusted Bun executable and a trusted temporary directory.

Bun can resolve modules above the test directory even with auto-install disabled. If `TMPDIR` or one of its ancestors contains `node_modules`, `package.json`, `tsconfig.json` or `jsconfig.json`, or the runner cannot check those paths, the plan marks targets as uncacheable. An explicit run still executes the tests, bypassing cache reads and writes. Both the plan and receipt explain why in `cacheDisabledReason`. Choose a clean `TMPDIR` outside the checkout to restore caching.

The receipt’s `cacheEnabled` records whether the run began with caching. If a resolver file appears during a cached run, the final check marks the receipt stale and prevents publication, including when individual tests passed. The version 2 target key ignores older records that might depend on ambient modules.

The SHA-256 key covers the ordered input content digests, target paths and argv, workspace configuration, platform, and Bun executable path, digest and revision. The cache defaults to a per-checkout directory under `$HOME/.cache/smithers-blood`. Choose a trusted external parent with `--cache-dir DIR`. Keep it private to the user running the checks. A cache record is local execution state, with no external attestation or authority to promote a commit.

Every request reads the current inputs. Only a successful target execution can write a record, and the runner rechecks the input snapshot before publishing. Missing or malformed records cause misses. A plan, prediction, test failure or stale run cannot create a hit. `--no-cache` bypasses reads and writes. For Git checkouts, `dirty` covers the declared files compared with HEAD. In a plain directory the receipt carries a snapshot digest and sets `dirty` to true.

## Reproduce the cache check

The integration test uses temporary directories. It also changes a module in an ancestor of the staging directory and compares both runs with a direct Bun invocation. A final test introduces a TypeScript configuration file during execution and checks that no new receipt enters the cache. From the Blood repository root, run the synthetic fixture first. For the historical replay, supply a trusted local OpenCode Git checkout that contains both commits. Python 3 reads the Git blobs and checks each object ID without changing the checkout.

```sh
python3 packages/build-cli/test/cache_e2e.py dist/smithers-build
python3 packages/build-cli/test/cache_e2e.py dist/smithers-build --opencode /path/to/opencode
```

The historical pair is [cc6477a](https://github.com/anomalyco/opencode/commit/cc6477af9d56be09fa2ed9e75b2fe8e1098ba010) and [aa82fe3](https://github.com/anomalyco/opencode/commit/aa82fe3b6da417291bfcbc1e4934a34e12d78f83). Only the `session-turn` pair changes in the selected 16 files.

| Snapshot | Executed targets | Cache hits | Expected exit |
| --- | ---: | ---: | ---: |
| Parent | 8 | 0 | 0 |
| Updated module and tests | 1 | 7 | 0 |
| Parent module with updated tests | 1 | 7 | 1 |
| Restored update | 0 | 8 | 0 |

This check exercises manually declared inputs. Adding a test with external dependencies requires declaring all of its inputs and providing an appropriate runtime.
