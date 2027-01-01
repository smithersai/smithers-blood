# Save and replay CI queries

`smithers-ci codemode chain` and `smithers-blood codemode chain` share a typed query runner. Each query reads one saved OpenCode report. The installed Anomaly Code Mode provider supplies fresh answers. A complete journal can answer the same query list without Bun, a provider or a checkout.

The runner parses the report once per invocation. Preflight, fresh queries and replay verification share the same validated selection. A live chain still starts a separate provider for each unsettled call and verifies its tool name and result before journaling. Replays check the exact report bytes, including fields hidden from the provider.

## Start with one report

Use a trusted, private directory. Give each report and ordered query list its own journal. The example uses a Bun selection in `run.json` and a trusted runtime installed beside the CLI.

```sh
work="$(mktemp -d)"
printf '%s\n' '[{"_tag":"Summary"},{"_tag":"Selected","limit":5}]' > "$work/queries.json"
smithers-ci codemode chain --report run.json --journal "$work/run.db" < "$work/queries.json" > "$work/first.json"
smithers-blood codemode chain --report run.json --journal "$work/run.db" --replay-only < "$work/queries.json" > "$work/again.json"
cmp "$work/first.json" "$work/again.json"
```

Pass `--runtime DIR` on the first invocation if the [provider](../../codemode/README.md) is installed in another trusted directory. Keep it outside the inspected repository. This command accepts typed data. To supply code directly, use the separate `codemode --code` command.

An OpenCode Blood report accepts a different set of queries. This example returns the summary and first ten ranked tests.

```sh
printf '%s\n' '[{"_tag":"Summary"},{"_tag":"Tests","limit":10}]' |
  smithers-ci codemode chain --report native.json --journal "$work/native.db"
```

## Query contract

| Query | Report | Arguments |
| --- | --- | --- |
| `Summary` | All | None |
| `Selected` | Bun | Optional `offset` and `limit` |
| `Explain` | Bun | `file` with its repository-relative path |
| `History` | Bun coverage | `file` with its repository-relative path |
| `Batches` | Bun coverage | Optional `offset` and `limit` |
| `Tests` | Blood | Optional `offset` and `limit` |
| `Test` | Blood | `target` with the exact qualified test identity |

Send a JSON array of 1–64 objects. Each has the indicated `_tag` and only the fields listed. Pages start at offset 0 and default to 50 records. Limits range from 1 to 100. Omitted files remain hidden. An unavailable identity returns null. A page beyond the end returns an empty array. Queries must fit in 64 KiB and the report in 16 MiB. Each provider response, including the tool receipt, must fit in 256 KiB.

For [coverage JSON](../../../docs/opencode.md#audit-coverage-across-runs), use `[{"_tag":"Batches"},{"_tag":"History","file":"packages/core/test/plugin/warming.test.ts"}]`. The chain sees selected batches only. Use the [direct query](../../codemode/README.md#inspect-batch-history) for a one-time review of omitted files.

A successful response is `{"_tag":"Done","value":[...]}`. The values follow input order. Standard output stays empty on failure.

## Restart behavior

Each settlement enters the [SQLite journal](../README.md) before the next tool call. The start record binds the exact report bytes and the normalized ordered queries. Formatting a report differently changes its identity. The host checks the returned answers against an independent projection before writing output.

| Exit | Meaning | Action |
| --- | --- | --- |
| 0 | Complete and validated | Read the ordered values. |
| 2 | Invalid input, I/O failure or unavailable provider | Check the input, paths and runtime. Resume a partial run with the original inputs. |
| 3 | Missing, conflicting or inconsistent journal | Check the report and query list. Keep the original for inspection. |
| 4 | Incomplete replay | Omit `--replay-only` to finish the run with the original inputs. |

A normal restart may call the provider again for an **unsettled** read. It does not repeat settled calls. In replay-only mode, the host loads the existing log into an immutable store and supplies no executable provider. Even a missing final record causes a refusal. The journal can contain query arguments and returned rows. New journals are created exclusively with owner-only permissions. Keep the parent directory private and use a single writer. Storage checks detect damaged or contradictory records. They cannot authenticate a file supplied by another party.

## Check the installed commands

```sh
python3 -B packages/chain/test/cli.py dist/smithers-ci dist/smithers-blood "$runtime"
```

The [process test](../test/cli.py) kills a controlled host after the first settlement, resumes through the other command, checks sealed replay and exercises missing or damaged journals. Supply additional report paths after the runtime directory for real file selections and Blood suites.
