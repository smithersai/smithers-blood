# Local Layer 1 journal

The host supplies a private, trusted state directory outside any checkout. Its parent must already exist. Use the same directory for one connection throughout a session. The adapter rejects symlinks at the database, blob directory, shard and file boundaries. The host controls the parent path and prevents other writers from replacing directories.

```blood
let path = ci.journal.ready_database(directory)?
let db = smithers.sqlite.open(path, .Writer)?
defer smithers.sqlite.close(move db)?
ci.journal.initialize(db, directory)?
let recovered = ci.journal.recover(db, directory)?
let current = ci.journal.load(db, directory, lineage)?
let decisions = ci.journal.decisions(db, lineage)?
```

Use `ci.journal.load_positioned(db, directory, lineage)?` to load a checked checkpoint with its durable step. Load decisions in the same read transaction. Then call `ci.local.checked_snapshot(move checkpoint, decisions)?` to get the state and its local projection. To check a checkpoint you already hold, read `ci.journal.position(db, lineage)?` and pass the result to `ci.local.snapshot_of`. The [position tests](src/position_tests.blood) cover equal commit counts, retries and damaged head pointers. See [local observations](../local/RECORDS.md) for the receipt required after a rewrite.

[Cache projection tests](src/projection_tests.blood) reopen the writer and compare both the state digest and the projected record. Older lookup records retain their original bytes. Fenced publications, the observed generation and explicit null outputs remain in the ledger. The writer rejects records for another lineage and invalid nullable fields before publishing a checkpoint.

The caller provides `std.sys.Fs`, `std.Unsafe`, `smithers.sqlite.Native` and `std.mem.Arena`. Calls borrow the connection. Keep transactions outside one another. SQLite and filesystem failures retain their native types. `ci.journal.Error` distinguishes conflicts, corrupt records, corrupt writes, rejected inputs, resource limits, unavailable WAL mode and unsafe paths.

* `commit(db, directory, Committed { before, state, verdict, decision, requests, facts })` publishes the canonical state blob and then atomically compares the line digest, appends the step, replaces the head, enqueues requests and projects proof uses, incidents and cache records. Optional verdict and decision default to null. The two lists default to empty. Replay of an already committed transition to the current head is a no-op when the supplied prior digest is stale.
* `load` returns an optional authenticated core state. Only an absent head returns None. A mismatched digest, undecodable state or cross-line substitution fails. This is storage for core-produced states. The caller authenticates all evidence before deriving a state. The journal does not perform independent proof admission.
* `decisions(db, lineage)` returns non-null decisions in ascending step order, including earlier decisions for a repeated OID. Proofs and lookup attempts also survive in the state. The public proof timeline belongs to the Layer 2 head.safe log.
* `outbox(db, lineage)` returns pending demands in step and ordinal order, skipping invalid demands. `acknowledge(db, lineage, key)` is idempotent. `claim_effect(db, lineage, key)` returns New once, Unknown while unresolved or Settled with the original result. Reconcile Unknown with the interpreter before retrying an effect. The first `settle_effect(db, lineage, key, result)` after a claim wins.
* `put_blob(db, directory, bytes)` returns a lowercase SHA-256 digest. `get_blob(directory, digest)` returns verified optional byte storage. The limit is 64 MiB per binary blob. Canonical records accept up to 2 MiB of input and 100,000 values. The authenticated line checkpoint uses a separate typed encoder bounded to 8 MiB of encoded input and output, 750,000 values and 64 levels of nesting. The journal stores exactly the bytes used for the state digest. An aborted transaction can leave an unreferenced verified blob.
* `recover(db, directory)` removes interrupted temporary writes and reports missing or corrupt blob metadata in digest order. It leaves a broken line visibly corrupt. `forget(db, lineage)` clears that head and its outbox for a host-directed rebuild. Step history, acknowledgement receipts, projections and effects remain.

The shared schema consists of the twelve `l1_tables` definitions under WAL. Blood initialization also installs the `l1_ack` extension described below. The journal never reads a factory table. Run `blood test --guard --engine native packages/ci/journal/src/` for restart, concurrent connections, projection rollback, byte integrity and schema fixtures.

The [large-checkpoint regression](src/checkpoint_tests.blood) checks a 2,099,832-byte trusted state against the reference digest, commits it, reopens it and checks the digest again. The same state is too large for a generic canonical record.

## Proof history compatibility

The Stage 6 proof record adds `trust`, `basis` and `proved`. Its `keys` now includes every fresh and reused result. A checkpoint with no proofs and no open incident retains its original canonical bytes. The existing SQL schema is unchanged. The journal checks the correspondence between the per-unit rows and the key index before a commit and on load. A mismatched index fails before projection.

Older proof-bearing checkpoints omit evidence needed to authorize reuse. `load` returns `Error.Corrupt` for these checkpoints even when their blob digest is correct. `recover` preserves intact bytes and cannot reconstruct the missing observations. Preserve the original journal, reconcile any outstanding effects and rebuild from trusted history with fresh verification in a separate private directory. Never infer the missing records from reused keys or promote a historical head solely from the SQL projection. The [migration test](src/projection_tests.blood) pins the previous checkpoint digest and checks that loading it leaves the original outbox intact.

## Cache integrity evidence

`l1_cache_lookup.record` retains the original lookup, including any supplied signal. `l1_cache_signal` stores the effective diagnosis under the same lookup ID. A newly inferred contradiction adds a small `integrity` witness to the checkpoint ledger entry. Loading and committing a checkpoint verify the original digest, proof, trust, revoked membership, target, key and conflicting outputs against the quarantine. An inconsistent witness or duplicate lookup ID is rejected.

Existing lookups without a witness retain their original interpretation and encoding. The current proof set cannot establish which proofs were eligible at a historical read. Recovering a previously missed incident requires replay from the original ordered evidence. New checkpoints with witnesses need a reader that recognizes this optional field.

[Reopening a line](../execution/host/src/derive_flow.blood) keeps its original trust. Advancing the epoch and publishing new proofs leaves older diagnoses intact. The current line model retains proof history and has no event for replacing trust, compacting proofs or moving records across lineages. A checkpoint that removes the witness proof or changes its trust or lineage fails validation. Keep the original checkpoint for historical reads and initialize a separate line for unrelated trust. Never use a revoked witness as a fresh publication.

## Open incidents and pending probes

Stage 6 open incidents always include `withdrawn`, even when the list is empty. A checkpoint with an older open incident needs fresh reconciliation. Preserve the original journal and outstanding claims, then reconcile those effects before a rebuild. Adding an empty list by hand would leave earlier probe predicates and keys bound to a different request format. Closed incidents keep their previous shape.

The journal checks withdrawal membership and canonical order against the captured spine. It also reconstructs a pending probe from its role, bracket, candidate, tree plan and attempt. A mismatched predicate or request key makes a stored checkpoint corrupt. Supplying a different probe tree under the same identity at commit fails before publication. These consistency checks go beyond decoding the reference wire.

The outbox retains counterfactual plans in their original apply and revert order and skips malformed demands, including an explicit null plan. Historical pending rows can outlive an incident. Before execution compare the full row with `ci.chain.reconcile.pending_probe(state)` from the loaded line. Treat a missing or mismatched authorization as stale. An unresolved claim still requires reconciliation with the interpreter. [Replay cases](src/probe_replay_tests.blood) check the TypeScript checkpoint, interrupted claim and next decision after restart.

## Checkpoint compatibility

New lines start with an empty `cache.fixes` array. Earlier journals omitted the field and incorporated accepted fixes into the toolset itself. The reader preserves their exact bytes and treats that earlier toolset as an opaque base. It cannot reconstruct which targets earlier corrections touched. After the first new correction the ordered list records only new fixes.

The journal rejects empty or duplicate correction identities and contradictions with retained case validation. A correction survives retirement of its original investigation. [Restart cases](src/cache_fixes_tests.blood) verify the original digest and a subsequent write on the same line.

## Resume an interrupted drain

Persist each held arrival's disposition in its own step. Include the decision on acceptance or the refusal in the step facts. A restart loads the remaining queue from the line checkpoint. [The restart test](src/held_tests.blood) replays a disposition, rejects a stale update, and reopens the database to verify the pending suffix.

## Consuming durable requests

Use `strict_outbox(db, lineage)` for execution and for safety barriers. It rejects the entire pending snapshot if any key is empty or a demand cannot be decoded. The existing `outbox` reader continues to skip malformed demands for inspection.

Use `commit_ack(db, directory, step, key)` to consume a pending request and publish its consequences in a single write transaction. The caller must first compare the pending demand with the reducer's authorization. A failure recording the step, projections or receipt leaves the original request pending. An interrupted write may leave unreferenced, immutable checkpoint bytes.

An exact retry succeeds only at the journal sequence that consumed the key. The receipt binds the lineage, key, original request bytes and position, consuming sequence, before digest and canonical state digest, verdict, decision, facts and ordered requests including duplicates. The state uses its existing checkpoint budget. Two steps that leave the state unchanged still have distinct sequences. A changed field, an unrelated acknowledged key or a later step that happens to restore the same digest cannot establish replay. The journal checks the source and current step rows and verifies the existing checkpoint and its recorded length before publication. A retry cannot recreate a missing checkpoint.

A new measurement can coalesce with an identical pending key and canonical demand. Reissuing a consumed key or changing its demand conflicts and rolls back the entire step. This prevents creating a verifier with no request to deliver. Existing duplicate handling for other demand kinds is unchanged. See [verification recovery](../execution/VERIFY.md#restart-and-retry) for obtaining new measurement authority and [outbox tests](src/outbox_tests.blood) for rollback and replay cases.

### Upgrading existing journals

Call `ci.journal.initialize` on each opened writer before use. It creates `l1_ack` in the same transaction as the original schema. This adds one table without changing any of the twelve shared tables, the exported `l1_tables` and `l1_ddl` constants or the checkpoint bytes. Applying the original TypeScript DDL alone does not install the extension. Reapplying it after an upgrade preserves the receipts.

A pending legacy request can still be consumed. Earlier acknowledgements and standalone `acknowledge` calls have no reliable step association. No receipts are inferred for them, and trying to replay them with `commit_ack` returns `Conflict`. Reload the line and reconcile the result with the interpreter. Rebuilding a forgotten line does not reauthorize a previously consumed key. The ordinary `commit` replay rules are unchanged.

See [exact replay tests](src/ack_tests.blood) and [upgrade and recovery tests](src/ack_recovery_tests.blood).
