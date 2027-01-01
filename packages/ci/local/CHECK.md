# Planning a trusted check

`ci.factory_check` describes the factory calls and evaluates their replies. It has no host effects. The adapter supplies an authenticated runner, checkout resolution and access to one authorized factory line. A repository script, a cached prediction or a successful process exit cannot supply a proof.

| Invocation | Trusted request | Successful output |
| --- | --- | --- |
| `check --unsafe` | `verify` at checkout HEAD with `speculative: true` | The operation and an inspection of the measured revision. The text explicitly says “never a safe proof”. |
| `verify [REV] [--wait]` | `verify` at REV, defaulting to checkout HEAD | The settled operation with a proof for exactly the requested object. |
| `verify [REV] --cold` | The same request with `cold: true` | The same proof requirement plus a cold measurement. |

Bare `check` keeps its preview behavior. Hosts without a trusted runner keep the [local CLI fallback](CLI.md), including the inspection-only check and the unavailable verification response. An explicit `--unsafe` requests speculation. It grants no authority.

## Run the installed host

The [trusted comparison](../../../examples/ci/comparison/README.md) installs a Blood `ci.MeasurementRunner` and calls `ci.measured_command`. The host holds the line worker lock across planning, approval, Git sync, measurement and receipt settlement. It authorizes the goal before entering the runner. Private Git and SQLite back the [comparison host](../execution/explicit/HOST.md). A successful speculative request must leave the journal state unchanged. An ordinary success must match the journal's actual safe anchor. The local transaction publishes the measurement and terminal operation together. Only a verified ordinary pass emits `head.safe`.

The ordinary CLI, SDK and MCP have no access to this installed policy. Even an MCP client with a run grant cannot borrow it. Keep production authorizations outside the checkout.

## Adapter sequence

1. For supported factory commands with a configured runner, call `ci.factory_check.route(args)` on the original arguments. `.None` leaves normal dispatch in charge. The returned `command.parsed` carries location and idempotency options. Both trusted modes use method `verify`.
2. Build a `ci.factory_args.Context`. Resolve `command.revision_to_resolve` in the checkout. HEAD must come from that checkout even when the managed unsafe head is older. An explicit 40- or 64-digit lowercase hex object ID bypasses lookup.
3. Call `plan(command, context)` and submit `plan.call.method` and `plan.call.input` once. This is the only write. Keep the caller's grants, operation ID and checkout origin. An explicit speculative request measures without promotion or repair. The host owns validation of the actual proof against the journal and verifier.
4. Pass the acknowledgement to `after_start(plan, started)`. Drain work before reading `pending.call`, with or without `--wait`. Pass that operation to `settle(pending, reply)`. Both rendering and exit use this same snapshot.
5. Return the report from `.Finished`. For `.Inspect`, fetch `inspection.call` and call `inspected(inspection, revision)`. The revision supplies the original decision, never a substitute proof. Print `report.line` and one newline, then return `report.exit`.

Only a settled, issue-free `done` with matching evidence exits **0**. A failed operation, missing proof, wrong proof OID or insufficient freshness exits **1**. Blocked work exits **3** and shows the operation issue and remedy. Accepted, running and unknown states after the wait exit **4**. Arguments and backend errors follow the ordinary CLI handling. Invalid wire records, stale sequences, changed operation identities and a mismatched inspection OID or epoch fail closed as `ci.factory_check.Error`. Never fall back to a second write after such an error.

JSON mode preserves the operation wire shape. Successful speculative JSON wraps it as `{operation, revision}`. Human text uses the existing terminal escaping. The operation formatter describes the returned evidence even when it fails the requested freshness or identity check. Consumers should use the exit status.

## Recovery

Keep `--key` and `--rev` when supplied. Otherwise recover a pending key only for the same origin, principal and normalized method using `ci.local.pending_key`. For an explicit **or recovered** key with no explicit revision, use `ci.local.request_rev` to reconstruct the original write revision. A new invocation gets a fresh key. Body matching in the factory rejects a switch between speculative, warm and cold modes under the same key.

Automatic recovery requires the host to persist the pending verification identity and target. A sync checkpoint cannot stand in for it. The planner neither records work nor infers that an interrupted attempt is safe to reissue.

A retry for a live HEAD request uses its original checkout OID even if Git has moved. The host reclaims an accepted job. For a running job it projects an already committed decision if needed, marks the outcome unknown and exits 4. It leaves a receipt written before a failed publication in place for reconciliation. A new key would authorize a new attempt, so inspect the journal first.

## Comparison

From the Blood repository, run the guarded tests and point the fixture at a Smithers `packages/ci` directory from commit `ab9230be`.

```sh
blood test --guard --engine native --all-reaching packages/ci/src/factory_check_tests.blood
bun --no-install --no-env-file packages/ci/test/check_reference.ts "$SMITHERS_CI"
```

The fixture verifies the two reference files by SHA-256, replaces host imports with an in-memory client, and runs the original CLI dispatcher and rendering functions. The native test compares the digest of 90 transcripts covering both output formats, checkout and named revisions, both OID lengths, all operation states and warm, cold, missing or mismatched proofs. Neither test launches a repository job.
