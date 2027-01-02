# Run the local factory

Use this inside a trusted Git checkout. Start with a single commit for a fast review. No package install, network provider or workflow execution is required.

```sh
smithers-ci attach --history 1
smithers-ci status
smithers-ci inspect HEAD --limit 20
smithers-ci watch --after 0 --once
```

The local host reads **committed** Git objects. It stores receipts under a private directory outside your checkout. It leaves staged and unstaged changes alone. The default is `$XDG_STATE_HOME/smithers-ci/factory/<checkout-id>` or the equivalent under `$HOME/.local/state`. Override it with `SMITHERS_CI_STATE_DIR` or `--state-dir`. Use a directory owned by you with mode 0700 and choose a separate one per checkout. Scope records within a directory with `--repo` and `--line`.

## What a check means

`check --unsafe` updates the first-parent history and displays a speculative decision. This command has no speculative executor and returns **3** for an inspection without an execution receipt, even when the sync succeeded. A known verification failure or a line under repair returns **1**. The JSON response still contains `status` and `revision` after a successful inspection. Use `sync` followed by `inspect` if you need an inspection-only success code.

If a trusted host has already stored a measurement, `inspect` shows the result after restart. A failed observation has no public proof. A damaged row stops the read with exit 4. The local state directory is a trusted input.

The local classifier leaves unmeasured inputs missing. An abstention keeps all required checks in scope. When a required check on the unsafe head is blocked, `status` shows the reason and remedy even for a line synced by an older client. Line-level issues such as `no_checks` appear first. Both `status` and `inspect` summarize at most 100 issues, grouping checks by their full reason before clipping messages and remedies to 512 UTF-16 units. Page through `checks.next` to see every check, including those with the same reason.

`opencode --base HEAD^1 --run` is a separate, opt-in test selection. Its success cannot issue a factory proof. `verify --wait` returns `build_unavailable` until a trusted measurement runner is connected. There is no promotion or external status write. A checkout containing arbitrary scripts is never a verification authority.

The separate [trusted comparison example](../../../examples/ci/comparison/README.md) installs a narrowly scoped Blood runner. Its [check and verification contract](CHECK.md) covers proof validation, retry keys and interrupted writes.

## Commands

| Task | Invocation | What to expect |
| --- | --- | --- |
| Start a line | `attach --history 1` | The first attach defaults to 100 commits. Use 1–10,000 or `all`. A local history reaching 100,000 is refused. |
| Advance | `sync` or `check --unsafe` | Read a fresh private copy of the local Git object store. Refuse a rewritten first-parent path. |
| Inspect a revision | `inspect REV --json` | Defaults to the managed tip. Use the returned `checks.next` as `--after` for the next page. |
| Follow changes | `watch --after 0` | Emit events in sequence. Use `--once` for one bounded page. |
| Retrieve a write | `op ID` or `op --key KEY` | Repeat a write with the same key, revision and body to retrieve the original operation. |
| Update a setting | `settings set --cold-hours 12 --rev 0` | Read `settings` first. Supply its current revision to detect concurrent changes. |
| Save private guidance | `hint --stdin` or `hint --clear` | Public settings expose only `hasHint`. Guidance is local plaintext, so keep credentials out. |
| Review outstanding work | `queue`, `repairs`, `cache signals`, `cache silences` | The local host has no remote merge queue or repair service. |
| Stop tracking | `detach` | Keep prior receipts. Reads remain available. Reattach to resume the same line. |

The CLI, stdio MCP and trusted comparison host use the same [database version check](README.md#interrupted-writes-and-copied-databases). Opening a new, unstamped or version 1 store with a writer upgrades it to version 2. Earlier observations preserve their original bytes. A version 1 client will then refuse the store. If you see a newer version, keep the database and all sidecars together and switch to a compatible build. A detached write-ahead log may need recovery on a private copy. The [installed command tests](../../../test/local_version_e2e.py) verify that an incompatible store remains intact.

Use `--json` for machine output. Exit 0 means the command succeeded, 1 means failure or conflict, 2 means invalid input, 3 means missing, blocked or unsupported work, and 4 includes stale requests and infrastructure errors. Check the operation state as well as the exit status. Each accepted operation is saved before work starts. Layer-one commits and local projections use separate SQLite transactions. An interrupted process can leave an accepted or running operation. Inspect its ID and the managed head before issuing a new request.

## Recover an interrupted command

Use a stable key for a retryable inspection, for example `smithers-ci attach --history 3 --key review-one`. After an interruption, read `smithers-ci op --key review-one` and repeat the original command from the same checkout and line. The host checks the request and your current authorization before resuming the saved Git tip. A newer tip needs a separate `sync`. Reads never start a worker.

A live writer holds the line lock until it finishes. Leave the lock file in place. A process exit releases it automatically. [Recovery details](README.md#resume-an-interrupted-inspection) explain expiry, older operations and rewritten history. The [process tests](../../../test/local_recovery_e2e.py) cover interruption across database writes.

## MCP stdio

```sh
smithers-ci mcp --factory
```

The default is read-only. Grant individual scopes with `--allow-attach`, `--allow-run`, `--allow-manage`, `--allow-queue` and `--allow-repair`. The host validates and dispatches one complete frame at a time. The process handles writes synchronously. Fetch the operation to see its settled state. Only JSON-RPC replies go to stdout. [Protocol details](../api/README.md) and [installed tests](../../../test/local_e2e.py) cover frame handling, access and recovery.

The [concurrency test](../../../test/local_watch_e2e.py) starts a separate watcher and races two settings writers at the same revision. Exactly one writer wins. The watcher receives contiguous events, including the next Git head. Replaying an accepted write requires the original revision. When you omit `--rev`, the client uses the current revision, so a later retry with the same key can conflict. Retrieve the original result with `op --key KEY`.
