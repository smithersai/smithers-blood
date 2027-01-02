# Local incident and cache records

`ci.local.records` projects the incident and cache fields of a committed `ci.chain.core.State`. It follows [Smithers LocalRecords.ts](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/api/LocalRecords.ts). It has no host effects. Measurements and check attempts are separate inputs to the local revision view.

## Record and read a snapshot

Use `ci.local.snapshot_of(state, decisions)?` with the committed journal state. The returned snapshot holds a compact `Source`. It resolves silence rules against that graph once and keeps the information needed to project cache and incident records. It leaves the model and graph in the journal.

For SQLite, `ci.local.advance` saves observations in the same transaction as the operation and its events. A retry at the same sequence and chain hash keeps the original timestamps. A stale sequence, a different lineage or a different chain hash at the recorded sequence fails with `Conflict`. A read can see a newer journal before its local progress has committed. The journal loader remains responsible for authenticating that newer history.

`ci.local.current` projects the observed facts at the caller's time. The resulting view supplies `repairs`, `repair`, `cacheSignals`, `cacheSilences` and the status field `cacheHealth`. The command layer applies the principal's grants and cursor. Manual snapshots without journal observations can still provide the legacy cache ledger before the first checkpoint. They cannot replace a persisted observation.

For an in-memory host use one `Facts` record per line. Initialize `Facts { updated_at: at }` with the observation time in milliseconds. Record the first observation of a committed transition and reuse the saved facts when reading again.

```blood
let source = ci.local.records.capture(state)?
let facts = ci.local.records.record(previous, source, at)?
let projection = ci.local.records.present(source, facts, now)?
```

`observe(previous, state, at)` and `project(state, facts, now)` are the corresponding one-shot functions. Each public record passes `ci.api.validate_body` before it appears in the projection. Invalid times, malformed signals and invalid response bodies stop the read.

## Recover the evidence behind a repair

Use the same local progress transaction with an enriched snapshot when the host has the evidence.

* For a queue probe, call `ci.local.scheduled_snapshot_of(state, decisions, ledger)?` with the line’s committed Ultra ledger. Only a probe on an interior revision recorded as UNRUN gets `originallyUnrun: true`. Its outcome is independent. A checkpoint tip, unknown group or mismatched pull request in a matching record fails the read.
* After applying a fenced replacement, call `ci.local.repair_snapshot_of(before, event, committed, decisions)?`. The projection checks the event against the original line, then compares the entire replayed checkpoint with the committed one. It reports the new tip and up to the last 100 moves in original spine order. Retained commits above the anchor stay in place, dropped commits have no replacement, and rebased commits point to the authenticated survivor. Later arrivals remain separate.
* For a runtime guard invalidation, pass a fifth argument `.Some(observation)` with the host’s `ci.local.records.TrapObservation`. The event must match the assumption and revision and open a guard repair. The attempt and time come from the observation, the location and guard from the original rule, and the invalidation count from newly revoked proofs.

Record the snapshot with `ci.local.advance` on the first observation of that journal position. In memory, use `capture_repair` or `mark_unrun` followed by `record`. The [projection tests](src/records_repair_evidence_tests.blood) cover restart, replay, stale receipts and invalid joins. These records are diagnostics. They confer no authority to publish a replacement or advance the safe head.

A state-only read cannot recover a missing receipt, a guard attempt or an absent scheduler record. Old snapshots remain readable with their original empty fields. Hosts that supply only `snapshot_of` retain that behavior.

## Integrity diagnostics

For a contradictory cache hit, `cacheSignals` and `cacheHealth.catastrophic24h` use the effective incident recorded by the [chain reducer](../chain/README.md#detect-a-contradictory-hit). An absent or lower-severity producer report cannot hide the incident. Both cache sources emit one catastrophic row per affected lookup, with the original lookup ID, first-observed time, cause fingerprint and quarantined key. The original hit still contributes to the strict Bazel hit rate when its source is `strict_bazel`.

[Regression tests](src/records_cache_integrity_tests.blood) check reopening, repeated reads, severity filtering and the 24-hour boundary. This extends the earlier reference projection, which only read the producer signal.

## Retention and pagination

| Record | Observation and display rules |
| --- | --- |
| Incident | Keep the last 100 incident snapshots. Replace the open incident's snapshot when observing it. At read time the current phase supersedes the saved phase. A newly open incident can appear before its first observation. |
| Repair | Most recent first. A closed conflict is blocked. Other closed incidents resolve, retaining their original cause and observed probes. The public record includes the most recent 100 probes and an empty move list. |
| Cache signal | Keep 1,000 first-seen timestamps. Project every signal present in the ledger, newest first. A missing timestamp falls back to the supplied read time. A catastrophic signal names the latest catastrophic repair or a deterministic quarantine id and includes at most 32 keys. |
| Cache silence | Track active rules and retain their metadata after removal. The current Layer 1 scope controls matching. A matching silence takes precedence over the most recent case for the same source, kind, target and cause. |

The command reader filters before applying its offset cursor. `repairs`, `cacheSignals` and `cacheSilences` accept `after` and `limit`. A `repair` read accepts `probesAfter` and `movesAfter` independently. Validate each command response with `ci.api.validate_output`. The maximum page length is 100. Earlier probes outside the retained window cannot be recovered by pagination.

Only strict Bazel hits, memo hits and misses contribute to the hit rate over the full ledger. Catastrophes and applied fixes use the interval `(now − 24 hours, now]`. Pending investigations count open cases plus recurrences awaiting judgment.

Public ids and hashes retain valid values. Other values receive a canonical digest under the appropriate domain. Presentation clips text in UTF-16 units. If a cut would leave a lone high surrogate, Blood drops it before the ellipsis to preserve valid UTF-8.

## Checks

```sh
blood test --guard --all-reaching --engine native packages/ci/local/src
blood lint packages/ci/local/src
bun --no-install --no-env-file packages/ci/local/test/records_reference.ts /path/to/smithers/packages/ci/src
```

The last command reads the installed Smithers source at `ab9230be`. It exercises the original observation and projection functions across 48 generated snapshots, clipping and three timestamp failures. The corresponding Blood tests independently reconstruct the typed inputs and compare canonical digests. Other tests cover retention limits, filters, second pages, changed silence scopes, invalid records and nested probe cursors.
