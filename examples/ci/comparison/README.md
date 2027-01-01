# A local verification you can reproduce

Watch a native comparison pass, verify it independently, then see the next commit fail while the verified head stays in place. The demo creates temporary Git repositories and deletes them on exit. It needs Blood 0.0.30, Clang, SQLite, Python 3, Git and the system `/usr/bin/cmp`. Run from the workspace root.

```sh
mkdir -p dist
blood pkg fetch
blood build --frozen trusted_comparison.main -o dist/trusted-comparison
python3 -B examples/ci/comparison/check.py dist/trusted-comparison
```

| Operation | What the harness checks |
| --- | --- |
| `attach --history 1` and `check` | A recorded decision, no measurement, preview exits 3 |
| `check --unsafe --key trial` | Committed files match even with a dirty working file. The attempt is fresh. The safe head stays empty. |
| `verify --wait --key promote` | A second process receipt and a distinct proof establish the local safe head at `1ef81a961b21`. |
| `check --unsafe --key red` | The checkout advances to `f303368bc352`. Comparison fails with exit 1. The original safe head survives. |
| Repeat the keys and try a changed command | Three total receipts. No duplicate events, cold run, unapproved script or MCP execution. |

Two further runs inject SQLite failures while publishing a decision and a verified head. Both advance the checkout before restarting. Recovery restores the missing decision once and reports `unknown` for the interrupted measurement. The retry launches no process and publishes no safe proof. Reconcile the private journal and receipts before attempting a new measurement.

## Where the authority lives

[approval.blood](src/approval.blood) fixes the repository name, branch, complete fixture commit IDs, tool, paths, file contents and allowed modes. This example trusts its operating system and reads the system comparison binary's digest at invocation. The [Blood entry point](src/main.blood) installs the runner for two explicit CLI commands. [check.py](check.py) creates the fixtures and asserts the outcomes. It supplies no authority.

Keep this executable separate from the general-purpose CLI. Its permissions cover the fixture alone. It does not attest to an OpenCode build, execute package scripts, provide process isolation or publish a GitHub status. A production deployment needs independently provisioned tool identities, an isolated runner, authenticated evidence and a separate publishing policy.

Read the [command contract](../../../packages/ci/local/CHECK.md) and the [host contract](../../../packages/ci/execution/explicit/HOST.md) before integrating another runner.
