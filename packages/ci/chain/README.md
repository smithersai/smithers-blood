# Decision and proof history

The Blood package `ci.chain` has no host capabilities. A host owns identity checks, durable storage and serialization of updates. It supplies an authenticated analyzer identity and an independent recorder. The local OpenCode command only exercises analysis.

`State.seq` counts accepted commits. The [journal](../journal/README.md) also orders transitions between commits. `JournalPosition` carries that step and a canonical state digest outside the serialized state, so adding a position leaves prior checkpoint bytes unchanged. `check_position` binds the exact state to a nonzero step. The journal host supplies the trusted step number.

1. Create one state per tenant, repository, lineage, epoch and model generation with `begin`. Supply the parent preceding the first observed commit, or `.None` before a root.
2. Call `derive` with the integrated subject and an attempt identifier. Its frame binds the previous history digest, ordered parents, tree, graph, policies, model and decision digest. The attempt is part of the join key.
3. On the trusted host, check the response identity. Pass its answer and original frame to `resume`. Wrong joins, duplicate commits, forks, old epochs and mismatched issuers leave the state untouched. Each accepted decision moves the speculative head and replaces the pending tip.
4. Call `start_verification` when the verifier is idle. Send the complete returned `Tip` to the verifier. A later commit may replace the pending tip while verification continues. The verifier sets `proof.id = verification_id(tip, proof)` before the recorder authenticates the ID and proof body. Each restart after blocking gets a new key, even for the same commit. Keep that original ID on delivery. A proof issued before this protocol needs independent reverification.
5. Feed verification events through `reduce`. A candidate must match the active subject and pass [complete](../../targets/src/proof.blood) against the separately provisioned authority. After a revocation, use the new authority and the invalidation event before reading heads. It removes dependent anchors as well as directly revoked proofs. If the latest accepted commit loses its anchor, `start_verification` can issue a fresh ticket for the same subject without another commit. A proof bound to the withdrawn ticket is stale. Removing an older anchor preserves any newer work already pending or active. Blocking a line cancels active work and fences suspended decisions.

[Executable cases](src/heads_tests.blood) cover replay, stale frames, proof rejection, leapfrogging, rollback and blocking. Separate modules implement [cache triage](src/cache.blood) and [repair decisions](REPAIR.md). The host must persist its state and coordinate those modules. This package cannot authenticate a remote service, publish Git refs, or decide that a locally selected subset satisfies the full build.

See the [lifecycle tests](LIFECYCLE.md) for promotion, lease recovery, cache quarantine and the limits on omitting work.

For long-lived processes, [resident derivation frames](FRAMES.md) reuse the accepted prefix. Pick a frame protocol before sending the first request. Both paths write the same durable state.

## Derive a decision

1. Decode a `graph.Inspection`, then call [`obligations.freeze`](src/obligations.blood) with its parent obligations. Keep the result even when the condition is unknown. An unproved removal remains a blocker. A negative condition needs an explicit witness before it can discharge work.
2. Call [`graph.make_graph`](src/graph.blood) and `graph_digest`. Arm only proposed subsets of strict edges. Keep the strict graph for verification. The effective view is for early analysis. Internal job and edge indexes length-prefix the first component so embedded separators cannot account for another job or remove an unrelated edge.
3. Call [`classifier.decide`](src/classifier.blood) with the frozen plan, model generation and feature rows. The v4 reference uses 62 host signals plus two enrichment indicators. Text ties use UTF-16 order. Missing or malformed rows, protected changes, low support, stale generations and drift can force a full run. This is a separate model from the pinned OpenCode v3 file predictor.
4. Retain the returned classifier state. Feed [`learn`](src/classifier_learning.blood) only authenticated fresh results with known execution order. Keep the exact decision ID and unit. Replayed results do not create extra samples. Use `revoke_labels` when evidence is invalidated.

An adapter owns identity, safe integer ranges, uniqueness of units and outcomes, and provenance. Validate records before constructing typed inputs. No score, learned label or graph assumption is a verification receipt.

The [reference cases](src/classifier_differential_tests.blood) check decision identities and full model digests. [Graph tests](src/graph_tests.blood) cover content addresses, cycles, closure, assumption scope and embedded text separators. Run `blood test --guard --engine native --all-reaching packages/ci/chain/src/`.

## Verify a v4 proof

Use [decode_proof](src/proof_model.blood) on the original wire text. It rejects duplicate object members even when their spellings differ by a JSON escape. Supply [complete](src/proof.blood) with an independently constructed `Current` from the active subject, plan, issuer policy, clock and admissible earlier proofs. A candidate cannot supply its own trust context.

[Signed proofs](SIGNING.md) describes the optional trusted policy for admission, promotion and replay. Existing unsigned hosts retain their prior behavior. A claimed signature requires a matching verifier even on a legacy line.

The host attests the effective `inputs` observed on the checkout, resolved action `key` and actual `outputs` digest for every unit. Keys and outputs are 64 lowercase hexadecimal characters. An execution with no stored outputs reports `proof.empty_outputs`. Only a fresh execution can pass with that value. A repeated action key across distinct units, different inputs from the plan, or key drift from a previously proved execution on the same [basis](src/proof.blood) prevents promotion. The basis covers tree, planned inputs, graph, plan, tools, platform, environment, rules and trust. The host remains responsible for observing the real checkout and authenticating the execution.

Use `denials` for ordered explanations. A hit needs a clean attempt history and an unrevoked source record under the same trust that proved the same unit, observed inputs, key and outputs. [heads.current_for](src/heads_v4.blood) builds the authority from accepted records. After admission, `record_of` retains the passing rows and every fresh or reused key. [revoke_transitive](src/proof_revocation.blood) follows source references when a key or proof is withdrawn, including the run that originally produced the key.

[Reference cases](src/proof_tests.blood) pin the twelve-unit proof and both fresh and reused records against TypeScript. The [provenance cases](src/proof_provenance_tests.blood) rotate each result to its neighbor, recompute coverage and the proof ID, and compare all 72 ordered denials to Stage 6 `Proof.ts`. [Journal migration](../journal/README.md#proof-history-compatibility) describes the older wire format.

## Move a line between commits

Create the [v4 state](src/model_state.blood) from a trusted `core.LineInit`. The tenant, repository and line determine lineage. Trust, rules and toolset are recorded separately. [Commit decoding](src/commit_v4.blood) distinguishes an explicit null diff from a missing field. Validate first-parent succession before accepting a new commit, including at the start of a bounded import.

[heads.schedule](src/heads_v4.blood) returns the next state and its measurement requests. A scheduled revision stays unsafe until `promote` admits a complete proof for the current subject. After revocation only a surviving on-spine anchor can restore the safe head. The [head tests](src/heads_v4_tests.blood) exercise reuse, rollback and fresh recovery. [State](src/model_state_tests.blood) and [commit](src/commit_v4_tests.blood) cases pin identities, causal ordering and wire details.

## Resume a decision

[derive](src/derive_v4.blood) asks for a tree inspection, then a graph analysis. Keep the frame and original state together. [admit](src/evidence_v4.blood) checks the reply's issuer, expected capability, key, subject and payload address. `resume` refuses a stale frame before applying its contents. Persist a completed state with the matching decision and verdict, or leave the previous state intact on refusal.

[Derivation](src/derive_v4_tests.blood) and [evidence](src/evidence_v4_tests.blood) cases exercise both phases, held commits and changed replies. The [execution package](../execution) drives this loop for a local host.

## Reduce verification and cache events

Drive [reduce](src/derive_v4_reduce.blood) from trusted typed events or [reduce_wire](src/derive_v4_reduce_wire.blood) from a bounded wire value. Persist the transition's state, requests and facts together. A measurement must match the outstanding key, subject **and** commit. Invalid envelopes and undecodable proofs leave the request pending. An authenticated, decoded mismatch settles the request with ordered `denied:request_mismatch` facts for the commit, epoch or subject. It cannot promote a proof, open a new failure incident or teach the classifier. Direct `heads.promote` also checks any outstanding subject. Use the reducer to authenticate and settle a reply. When the first failing unit in canonical order supplies no failure ID, `derive.failure_fingerprint` groups the sorted set of all failing units. During replacement the reducer excludes revoked anchors from the retained prefix.

[Reconciliation cases](src/derive_v4_reconcile_tests.blood) exercise fencing, probes, repair and cold recovery. [Cache cases](src/derive_v4_triage_tests.blood) cover suppression, independent validation and revocation. [Reduction cases](src/derive_v4_reduce_tests.blood) include late training, mismatched commits and malformed event data.

A lookup may carry the actual and planned cache keys, a cause, publication outcome, output digest, storage refusal fingerprint and generation. The final three fields distinguish an omitted property in an older checkpoint from a known null. In Blood the corresponding `*_json` fields use empty text for absence and `std.json.encode(option)` for a present nullable value. The reducer rejects other shapes before appending to the ledger. Those exact wire values participate in duplicate detection.

[State encoding](src/model_state_checkpoint.blood) permits up to 8 MiB and 750,000 values for a trusted typed checkpoint. The existing per-record limits still apply to external observations and command inputs. The [pending-window test](src/model_state_checkpoint_tests.blood) compares its digest with the reference after crossing 100,000 values.

### Detect a contradictory hit

For both `classifier` and `strict_bazel`, `ci.chain.cache_triage.integrity_break_of(state, record)?` compares a hit with the unrevoked proofs in the current trust domain. It needs the actual key and a non-null output digest. At least one proof must name that target and key. If any of those proofs published the reported output, the hit passes this comparison. Misses, memo hits and unknown keys cannot establish a contradiction.

`record_lookup` checks this evidence before revocation. A contradiction overrides a missing or efficiency signal with `cas_integrity_mismatch`. An explicit catastrophic signal retains priority. The reducer quarantines the key, revokes dependent anchors, and records a proof ID and admission epoch in the optional ledger field `integrity`. The lookup ID still hashes the original record. A duplicate produces no second incident or request. Use `effective_signal(state, lookup)?` to read the recorded diagnosis after that proof has been revoked. Later publications cannot change a historical finding. [Regression cases](src/derive_v4_triage_tests.blood) cover both sources, multiple publications, prior revocations and replay.

## Replay a reconciliation probe

Decode original demand JSON with [core.decode_demand](src/model_state_demand.blood). Reconstruct [reconcile.pending_probe](src/derive_v4_reconcile.blood) from the authenticated checkpoint and compare the entire returned request with the pending row. A matching request authorizes exactly one probe tree. An absent `counterfactual` asks for `oid` as-is. Explicit null is invalid.

For a counterfactual, create a private checkout of `base`, cherry-pick `apply` in order, then undo `revert` in order. The minus-suspect probe starts from the current tip and reverts the candidate. The suspect-only probe starts from the original anchor and applies just the candidate. If the requested tree cannot be built, report `infra`. Substituting a direct checkout can assign blame to the wrong commit. The predicate binds the role, candidate and full counterfactual plan. Use the request key and **bracket** as the reply identity and subject. An indeterminate retry retains the plan and has a new key.

[Search](src/derive_v4_reconcile_search.blood) moves past earlier failures with a different fingerprint. If subtracting the suspect still reproduces the same failure, it rescans the suffix and reuses decisive observations of unchanged commits. [Reference traces](src/derive_v4_counterfactual_tests.blood) pin the request sequences and final transitions for four fail, fix, fail histories. If a new arrival has moved the tip beyond the captured bracket and no suffix remains, Blood stops with `conflict:minus_suspect` and no blame. This guard prevents an empty recursive rescan in the reference algorithm. A catastrophic cache signal also clears every silence covering the target, including rules from a different source. Unrelated rules and cases in other scopes survive.

## Account for a replacement

A queue `Diverged` event may include a `withdrawn` list. The list must contain only commits above the anchor within the captured interval. Null is invalid. The core sorts and deduplicates withdrawals and binds them to the intent separately from blame. Use [reconcile.drops_of](src/derive_v4_reconcile_lock.blood) for the intended drops. A sync rebase may also omit patches already present upstream.

The [replacement receipt](src/derive_v4_reconcile_replace.blood) must account for the suffix exactly once. Survivors keep the original line order and form a continuous first-parent chain from the retained prefix. With no survivors and no drops a sync keeps the whole line. A retained anchor must have an unrevoked proof, including when it was the current safe head. Blood refuses a missing or inverted anchor interval before indexing the spine and never restores a revoked safe head. [Queue and sync cases](src/derive_v4_replacement_tests.blood) cover held replay after release and invalid parent chains, ordering and drops.

## Verify a cold repair and withdraw contradicted evidence

A successful cold probe fences earlier work by advancing the epoch and generation. It emits `reverify:<oid>` and a **fresh** measurement of the captured commit. The incident stays open. A complete proof without reuse closes it and promotes the commit, even when an older epoch already held that safe head. A denied proof leaves a visible `conflict:reverify`. Replaying a quarantined key is still forbidden.

A failed audit withdraws the proved suffix above the independent base, including proofs issued after the audited commit, and rolls back the affected classifier labels. A missing, equal or later base provides no independent lower bound. The reducer withdraws trust from the audited commit onward and blocks without assigning blame. A proposed commit absent from the line cannot revoke evidence.

For both cache sources a new distinct commit replaces an outstanding recurrence judgment with a request over all observed commits. A reply to the earlier key cannot install a silence. [Regression cases](src/derive_v4_safety_tests.blood) exercise both revision directions, label rollback, cold proof admission and delayed judgments against the refreshed TypeScript reducers.

## Cache fixes and tool identity

A successful correction appends its case, target and fix to the line in acceptance order. The configured toolset stays stable. [`tools_of`](src/derive_v4_triage.blood) combines the base and every accepted fix for the next analysis key, request and proof subject. Only proposed fixes with structural, perturbed-input and cold-parity checks plus a positive measured reuse gain qualify.

For a cache investigation use `toolset_scope_of(state, target)`. It includes the target and all its strict dependencies, even when an assumption omits an edge from the execution plan. A change to a shared library reopens investigations of its consumers. It leaves a disconnected project's silence valid. A target absent from the graph still includes its own fixes. [Reference cases](src/derive_v4_toolset_tests.blood) exercise cyclic edges and acceptance order.

## Resume held arrivals

A durable host calls [`reconcile.next_held(state)`](src/derive_v4_reconcile.blood) to peek at the oldest arrival. An incident or a head lock pauses this queue. Derive the returned commit against the same state. Successful derivation removes that OID in the checkpoint containing its decision. Persist the entire transition before reading the next arrival.

For a definitive refusal, record the reason with `reconcile.dispose_held(state, oid)` against the original digest. Leave transient failures queued. Repeating a disposition leaves the other arrivals in order. Reserve `drain` for an in-memory caller that takes the whole batch atomically. [Decision cases](src/derive_v4_held_tests.blood) compare the queue and state identities with the TypeScript implementation.

## Evaluate a campaign snapshot

See [Stage 7 evaluation profiles](EVALUATION.md) for optional mechanics and release checks. The release profile binds raw receipt bytes and refuses simulated evidence. The flagless command keeps the original schema.

[`smithers-ci factory evaluate`](CAMPAIGN.md) compares one supplied set of 1,000 terminal receipts to a frozen 10,000-row roster, bound reports and 14 mandatory floors. Missing or inconsistent evidence returns no score. A complete snapshot reports separate totals for all pins and the sealed subset. The host authenticates the inputs and owns any release decision.

Use [`reconcile.pending_reverification`](src/derive_v4_reconcile.blood) after a successful cold probe to reconstruct the authorized request from the captured commit, active epoch, ordered units and original incident ID. It rejects contradictory pending state. The [checkout adapter](../adapters/README.md) compares both the request identity and the full demand before dispatch and again on delivery. Holding a head lock or dropping the fresh-execution requirement prevents dispatch.
