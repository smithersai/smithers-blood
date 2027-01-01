# Smithers scorers in Blood

The `scorers` package ports the core of [`@smthrs/scorers` at ab9230be](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/agent/scorers). Add `Dep { name: "scorers" }` to a workspace package and use the namespace `smithers.scorers`. The package declares no host capabilities. It depends on the workspace canonical JSON and crypto packages. Parallel batches require the caller's scheduler.

## Grade a fixed answer

```blood
let scorer = smithers.scorers.exact()?
let input = smithers.scorers.decode_input(
    r#"{"input":"Capital of France?","output":"  Paris\n","groundTruth":"Paris"}"#
)?
let score = scorer.score(input)?
assert score.score == 1.0
```

[The consumer example](src/consumer_tests.blood) binds this scorer to a target, records a result, saves and restores a checkpoint, retries the same job and grades the single stored observation. Run it from the workspace root.

```sh
blood test --guard --engine native packages/scorers/src/consumer_tests.blood
```

| Constructor | Behavior |
| --- | --- |
| `exact()` | Collapse ECMAScript whitespace and trim both strings. Comparison remains case-sensitive. |
| `contains()` | Test the original output for the literal ground truth. |
| `latency(max_ms, warn_ms)` | Read a number from `context` or `context.latencyMs`. Award full credit through the warning threshold and decrease linearly to zero at the maximum. Omitting the warning threshold gives full credit through the inclusive maximum. |
| `diff_size(max)` | Count additions and removals inside complete unified diff hunks. |
| `touched_files(max)` | Count distinct decoded paths, including metadata-only changes and deletions. |

Non-text answers to text checks, malformed diffs and missing latency context return an inconclusive error. No diff scorer opens a repository. The top-level optional `latencyMs` is carried as input data. The latency scorer reads context, as the pinned implementation does.

## Check text and actions

Use [`smithers.scorers.checks`](src/checks.blood) for phrase groups, opening text, quoted code, links, labels, paths, word and question counts, truncation and emitted actions. Combine named checks with `all` or pass them to `score_result` for a score and reasons. The [agent regression suite](../eval-agent/README.md) uses these checks to grade recorded turns. The [tests](src/checks_tests.blood) cover Unicode boundaries, quote folding and link targets. The supported patterns are intentionally narrow. See the suite’s limits before adding new regular expressions.

## Bind and sample

`make(Declaration)` creates a custom scorer. Use `decode_declaration` for incoming declaration JSON, `decode_input` and `decode_result` for typed scorer data, and `decode_observation` for stored evidence. These entry points reject duplicate object members. The input and result helpers distinguish omitted optional JSON values from explicit nulls.

`scorer.scorer_key()` is the lowercase SHA-256 digest of the canonical JSON object containing `id`, `version` and `config`. Missing configuration becomes null. The scorer snapshots its declaration. Display names, descriptions, effects and sorted unique capability labels do not change the key or grant execution authority. The host must change the version when it changes behavior.

`Binding.bind(identity, target)` selects a matching flow name and applies the sampling policy. The default is `.All`. An unselected target produces `.None` and allocates no job. `decode_sampling` and `encode_sampling` support `"all"`, `"none"` and `{"ratio":0.25,"seed":"v1"}`. Ratios must lie strictly between zero and one. The length prefixes count UTF-16 units and the sampling hash processes UTF-8 bytes. `job_identity(parts)` frames each part independently. Include the occurrence or run, step and scorer so intentional repetitions receive distinct identities.

## Run, record and replay

Provide an `Evaluator`, a `Redactor` and a `ScoreStore` around `run(job)`. Use `Evaluator.BuiltinsOnly` for native scoring. A custom evaluator receives the declaration and typed input. The host must allowlist and implement its own scorer versions. A scorer failure or invalid score becomes an inconclusive observation carrying the error code. Raise `Interrupted` to cancel without recording a score.

`run_batch_correlated(jobs, concurrency)` returns ordered outcomes. Provide `std.tasks.PoolTasks` for concurrent work. Batches run in waves of at most 64 jobs. An interruption stops later waves while already admitted siblings may complete. `run_batch` projects the observations alone. Use the correlated form whenever persistence matters.

| Recorded | Meaning |
| --- | --- |
| `.Persisted` | The selected store accepted this identity and row together. Memory storage lasts only for that layer. |
| `.Duplicate` | An earlier observation owns the identity. The returned observation comes from this evaluation. Read the store to grade the original. |
| `.Failed` | The store refused the write. Treat the missing durable evidence as an environment fault if the gate requires persistence. |

The scorer can run again on retry. Recording once deduplicates observations only. A score of zero is a measurement. An inconclusive result contributes no numeric score.

- `ScoreStore.Memory(empty())` serializes concurrent claims in memory. `ScoreStore.read()` returns an independent ledger snapshot.
- `ledger.record(row)` appends an unkeyed observation. `ledger.record_once(identity, row)` validates before claiming the identity. On a duplicate, compare with the original redacted row from `ledger.observation_for(identity)` before crediting a retry. An unkeyed or pruned row cannot satisfy this lookup. `ledger.checkpoint()` and `restore(bytes)` support the versioned Blood checkpoint format. Keep the original bytes in trusted application storage. Parsing validates rows and uniqueness but cannot attest to their origin.
- `ScoreStore.Journal(move initial)` requires an injected `Checkpoint.replace(previous, next)`. Seed storage with the exact `empty().checkpoint()` bytes, or restore an existing checkpoint with the same redaction policy. The host must atomically compare and replace those bytes, reject a mismatch, and avoid calling back into the store under its lock. Failed writes leave local state unchanged. After an ambiguous write, discard that layer and restore from durable storage. The journal rewrites the entire snapshot per successful claim. It is intended for small ledgers.
- `observations(target, key, page)` sorts by time then insertion order. The exclusive `before` filter precedes offset and limit. `aggregate` uses all matching rows and distinguishes no observations from all inconclusive. `prune(older_than)` releases both rows and their claims strictly before the cutoff. To persist a pruning operation, apply it to a snapshot outside the live writer, atomically replace the checkpoint and reopen the writer.

Diagnostic policy is explicit. `Redactor.Withhold` hides reasons and metadata. `Redactor.Conservative` suppresses strings and fields with common sensitive markers for controlled fixtures. It cannot detect every secret or reproduce every upstream journal rewrite. For arbitrary data use withholding or a trusted, idempotent host redactor. Keep identifiers and case names free of secrets. Reasons are bounded at 1,024 UTF-8 bytes and metadata at 65,536 bytes after redaction. Direct ledger writes reject oversized reasons. Job identities are limited to 512 bytes and pages to 1,000 observations. JSON ingress and checkpoint replay use a 2 MiB limit and reject nesting beyond 64 levels.

## Decide a gate

Convert stored rows to samples with `row.sample(case_name)`. Use `mean`, `min` and `per_case`, passing one ordered `Threshold` per named case. The mean tolerance is 1e-9. Minimum and per-case gates use strict thresholds. Both missing and measured cases retain their diagnostics. `combine` preserves failures ahead of unresolved evidence even when a verdict has no reasons. `grade` returns a summary and the Smithers exit convention.

| Exit code | Meaning |
| --- | --- |
| 0 | Clean pass |
| 1 | Measured failure, including a failure alongside unresolved evidence |
| 5 | Undecidable or a pass with unresolved evidence |

An empty gate list with no faults passes upstream. Include an actual numeric gate when an empty dataset must block a run. An empty mean or minimum is inconclusive.

## Verify parity

```sh
blood check --all-errors packages/scorers/src
blood lint packages/scorers/src
blood test --guard --engine native --all-reaching packages/scorers/src
blood test --asan --engine native --all-reaching packages/scorers/src
```

[The reference generator](test/reference.py) reads the pinned Git blobs and emits a standalone test program requiring Effect 4.1.1. It runs the upstream canonicalizer, scorer constructors, sampling, gates, latency and diff logic. Bun supplies SHA-256. Run these commands where Bun can resolve that installed Effect version.

```sh
mkdir -p dist
python3 packages/scorers/test/reference.py /path/to/smithers > dist/scorers-reference.ts
bun --no-install --no-env-file dist/scorers-reference.ts
```

[The native comparison](src/reference_tests.blood) checks seven identities, 315 sampling decisions, 784 grades, 24 latency results and 96 diff results against the ordered digests. [Store and batch tests](src/scoring_tests.blood) use injected synthetic effects for cancellation, concurrent claims, failed writes and restart.

The package includes no model provider, shell execution, schema decoder registry, rubric engine, general text-check library, SQL driver or upstream SQL migrations. Its checkpoint is specific to this Blood implementation. No evaluator capability is installed automatically.
