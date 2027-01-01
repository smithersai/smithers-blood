# Decision and proof history

The Blood package `ci.chain` has no host capabilities. A host owns identity checks, durable storage and serialization of updates. It supplies an authenticated analyzer identity and an independent recorder. The local OpenCode command only exercises analysis.

1. Create one state per tenant, repository, lineage, epoch and model generation with `begin`. Supply the parent preceding the first observed commit, or `.None` before a root.
2. Call `derive` with the integrated subject and an attempt identifier. Its frame binds the previous history digest, ordered parents, tree, graph, policies, model and decision digest. The attempt is part of the join key.
3. On the trusted host, check the response identity. Pass its answer and original frame to `resume`. Wrong joins, duplicate commits, forks, old epochs and mismatched issuers leave the state untouched. Each accepted decision moves the speculative head and replaces the pending tip.
4. Call `start_verification` when the verifier is idle. A later commit may replace the pending tip while a proof is being collected for this snapshot.
5. Feed verification events through `reduce`. A candidate must match the active subject and pass [complete](../../targets/src/proof.blood) against the separately provisioned authority. After a revocation, use the new authority and the invalidation event before reading heads. It removes dependent anchors as well as directly revoked proofs. Blocking a line cancels active work and fences suspended decisions.

[Executable cases](src/heads_tests.blood) cover replay, stale frames, proof rejection, leapfrogging, rollback and blocking. Separate modules implement [cache triage](src/cache.blood) and [repair decisions](REPAIR.md). The host must persist its state and coordinate those modules. This package cannot authenticate a remote service, publish Git refs, or decide that a locally selected subset satisfies the full build.
