# Local incident and cache records

`ci.local.records` projects the incident and cache fields of a committed `ci.chain.core.State`. It follows [Smithers LocalRecords.ts](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/api/LocalRecords.ts). It has no host effects. Measurements and check attempts are separate inputs to the local revision view.

## Record and read a snapshot

The journal orders every committed transition by step. The reducer’s sequence counts accepted commits. A repair can revoke a proof, change the chain or drop the tip without changing that count.

Read the state, journal position and decisions in the same SQLite transaction. The [CLI](../src/factory_sync.blood) uses `ci.journal.load_positioned` and `ci.local.checked_snapshot` so each read checks the canonical digest once. A host with a separate state and position can use `ci.local.snapshot_of(state, decisions, position)?`. This checks the digest before constructing the view.

`ci.local.advance` stores observations, operation progress and events together. A retry at the same journal step keeps its first timestamps. It may fill in missing scheduler, receipt or guard evidence. A persisted journal position rules out a missing or older position, a different lineage, a lower commit count or a different checkpoint at the same step. A higher step by itself cannot justify a new chain at the same commit count. Supply the replacement receipt as described below. A read can see a newer journal before its local progress commits. The host authenticates the history and owns the state directory.

Legacy hosts can omit the position until they first persist one. The legacy sequence and chain cannot distinguish every transition. To prevent stale reads across steps with identical commit counts, upgrade the host and [the local store](README.md) together.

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

* For a queue probe, call `ci.local.scheduled_snapshot_of(state, decisions, ledger, position)?` with the line’s committed Ultra ledger. Only a probe on an interior revision recorded as UNRUN gets `originallyUnrun: true`. Its outcome is independent. A checkpoint tip, unknown group or mismatched pull request in a matching record fails the read. For multi-commit groups use the [original membership records](../factory/README.md) to establish which commit belonged to which member.
* After applying a fenced replacement, call `ci.local.repair_snapshot_of(before, event, committed, decisions, .None, position)?`. The projection checks the event against the original line, then compares the entire replayed checkpoint with the committed one. It reports the new tip and up to the last 100 moves in original spine order. Retained commits above the anchor stay in place, dropped commits have no replacement, and rebased commits point to the authenticated survivor. Later arrivals remain separate. The local store removes decision times for dropped revisions so a subsequent sync can start at the retained tip.
* For a runtime guard invalidation, pass a fifth argument `.Some(observation)` with the host’s `ci.local.records.TrapObservation`. The event must match the assumption and a revision on the original line and open a guard repair. That revision may precede the repair window. The attempt and time come from the observation, the location and guard from the original rule, and the invalidation count from newly revoked proofs.

Pass the enriched snapshot to `ci.local.advance` at the corresponding journal step. If the repair host has already accepted a survivor, use the recovery procedure below. In memory, use `capture_repair` or `mark_unrun` followed by `record`. The [projection tests](src/records_repair_evidence_tests.blood) cover restart, replay, stale receipts and invalid joins. These records are diagnostics. They confer no authority to publish a replacement or advance the safe head.

A state-only read cannot recover a missing receipt, a guard attempt or an absent scheduler record. Old snapshots remain readable with their original empty fields. Hosts that supply only `snapshot_of` retain that behavior.

### Resume after a repair with survivors

An L1 repair can finish between two L2 syncs. A settled sync may still have decision times for the old tip. There are two supported orders.

* If L2 records the replacement first, pass the enriched `repair_snapshot_of` snapshot to `advance`. Once committed, the host can use ordinary snapshots while L1 accepts the surviving commits, even across a restart.
* If L1 has already released the lock and accepted one or more survivors, use `ci.local.repaired_snapshot_of(before, event, replaced, current, decisions, position)?` for reads and the next sync through its first `advance`. Supply the authenticated state immediately before replacement, the exact replacement event, and its immediate committed result. The last three arguments describe the **current** journal checkpoint. Keep this evidence until L2 records the change. A status read alone never updates L2.

The second path replays the replacement and checks its closed incident. Both paths verify the ordered survivor prefix on the retained base, the epoch, the accepted count, and the chain folded over each OID and decision ID. A later unrelated arrival needs its own staged sync. Record each repair before another incident opens. The host authenticates the L1 history and supplies its verified decision rows as usual.

The optional `observed.survivors` field in local facts retains the cursor and outstanding OIDs. No SQL migration is required. A legacy record lacking the field needs the same explicit evidence if the survivor has already landed. The next staged ordinary decision clears the cursor. The [SQLite regressions](src/records_survivor_tests.blood) cover both orders, a reopened database, stale tips, a mismatched chain and a subsequent sync.

## Integrity diagnostics

For a contradictory cache hit, `cacheSignals` and `cacheHealth.catastrophic24h` use the effective incident recorded by the [chain reducer](../chain/README.md#detect-a-contradictory-hit). An absent or lower-severity producer report cannot hide the incident. Both cache sources emit one catastrophic row per affected lookup, with the original lookup ID, first-observed time, cause fingerprint and quarantined key. The original hit still contributes to the strict Bazel hit rate when its source is `strict_bazel`.

[Regression tests](src/records_cache_integrity_tests.blood) check reopening, repeated reads, severity filtering and the 24-hour boundary. This extends the earlier reference projection, which only read the producer signal.

## Retention and pagination

| Record | Observation and display rules |
| --- | --- |
| Incident | Keep the last 100 incident snapshots. Replace the open incident's snapshot when observing it. At read time the current phase supersedes the saved phase. A newly open incident can appear before its first observation. |
| Repair | Most recent first. A closed conflict is blocked. Other closed incidents resolve, retaining their original cause and observed probes. The public record includes up to 100 recent probes and 100 recent moves. A repair without a replacement receipt has no moves. |
| Cache signal | Keep 1,000 first-seen timestamps. Project every signal present in the ledger, newest first. A missing timestamp falls back to the supplied read time. Beyond 1,000 retained timestamps, an older signal can therefore count as recent and the 24-hour total can overstate actual activity. A catastrophic signal names the latest catastrophic repair or a deterministic quarantine id and includes at most 32 keys. |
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
