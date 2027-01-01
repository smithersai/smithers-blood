# Decision and proof history

The Blood package `ci.chain` has no host capabilities. A host owns identity checks, durable storage and serialization of updates. It supplies an authenticated analyzer identity and an independent recorder. The local OpenCode command only exercises analysis.

1. Create one state per tenant, repository, lineage, epoch and model generation with `begin`. Supply the parent preceding the first observed commit, or `.None` before a root.
2. Call `derive` with the integrated subject and an attempt identifier. Its frame binds the previous history digest, ordered parents, tree, graph, policies, model and decision digest. The attempt is part of the join key.
3. On the trusted host, check the response identity. Pass its answer and original frame to `resume`. Wrong joins, duplicate commits, forks, old epochs and mismatched issuers leave the state untouched. Each accepted decision moves the speculative head and replaces the pending tip.
4. Call `start_verification` when the verifier is idle. Send the complete returned `Tip` to the verifier. A later commit may replace the pending tip while verification continues. The verifier sets `proof.id = verification_id(tip, proof)` before the recorder authenticates the ID and proof body. Each restart after blocking gets a new key, even for the same commit. Keep that original ID on delivery. A proof issued before this protocol needs independent reverification.
5. Feed verification events through `reduce`. A candidate must match the active subject and pass [complete](../../targets/src/proof.blood) against the separately provisioned authority. After a revocation, use the new authority and the invalidation event before reading heads. It removes dependent anchors as well as directly revoked proofs. Blocking a line cancels active work and fences suspended decisions.

[Executable cases](src/heads_tests.blood) cover replay, stale frames, proof rejection, leapfrogging, rollback and blocking. Separate modules implement [cache triage](src/cache.blood) and [repair decisions](REPAIR.md). The host must persist its state and coordinate those modules. This package cannot authenticate a remote service, publish Git refs, or decide that a locally selected subset satisfies the full build.

## Derive a decision

1. Decode a `graph.Inspection`, then call [`obligations.freeze`](src/obligations.blood) with its parent obligations. Keep the result even when the condition is unknown. An unproved removal remains a blocker. A negative condition needs an explicit witness before it can discharge work.
2. Call [`graph.make_graph`](src/graph.blood) and `graph_digest`. Arm only proposed subsets of strict edges. Keep the strict graph for verification. The effective view is for early analysis. Internal job and edge indexes length-prefix the first component so embedded separators cannot account for another job or remove an unrelated edge.
3. Call [`classifier.decide`](src/classifier.blood) with the frozen plan, model generation and feature rows. The v4 reference uses 62 host signals plus two enrichment indicators. Text ties use UTF-16 order. Missing or malformed rows, protected changes, low support, stale generations and drift can force a full run. This is a separate model from the pinned OpenCode v3 file predictor.
4. Retain the returned classifier state. Feed [`learn`](src/classifier_learning.blood) only authenticated fresh results with known execution order. Keep the exact decision ID and unit. Replayed results do not create extra samples. Use `revoke_labels` when evidence is invalidated.

An adapter owns identity, safe integer ranges, uniqueness of units and outcomes, and provenance. Validate records before constructing typed inputs. No score, learned label or graph assumption is a verification receipt.

The [reference cases](src/classifier_differential_tests.blood) check decision identities and full model digests. [Graph tests](src/graph_tests.blood) cover content addresses, cycles, closure, assumption scope and embedded text separators. Run `blood test --guard --engine native --all-reaching packages/ci/chain/src/`.
