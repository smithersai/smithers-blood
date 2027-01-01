# CI repair decisions

`ci.chain.repair` implements the pure probing and fencing rules for internal recovery. It has no filesystem, Git, process, network or storage effects. It cannot move a ref. The caller supplies authenticated evidence, a serialized durable state store and the actual internal ref transaction.

## Probe a captured line

1. Capture `Vec<Point>` in first-parent order, oldest first. Include a certified, independent, untainted ancestor before the suspect lineage. `anchor(spine, before)` searches strictly before that index. For a cold audit, pass the earliest suspect index, even when the disputed tip was once certified.
2. Call `next_probe(trigger, spine, before, controls)`. A `Run` names a point and a phase. Record the fresh trial against that exact OID and call again. The midpoint orders the search. An unknown earlier point still gets audited before quarantine.
3. A red point needs two distinct fresh runs with the same fingerprint and a passing predecessor. Supply `Controls` for the captured tip, parent and suspect. The minus-suspect control must pass and an isolated run must reproduce the same fingerprint. Ambiguity halts without assigning blame. An infrastructure failure or mixed result also halts. After a recorded recovery, set `recovery_from` to the index of the first new trial and retain the original evidence. Clearing the incident requires two independent fresh identical passes.
4. `Quarantine` names one suspect. Stage every survivor in order, then repeat discovery and verification on the rebuilt line to uncover later failures. `SameOid` retains the entire code sequence and advances the logical counters. `Clean` requires no replacement. `Halt` never authorizes a drop.

`common_base` identifies the latest common certified ancestor for offline reconciliation. `queue_prefix` compares ordered proposal ID and source OID pairs to find the first queue change. Workspace preservation, source-branch handling and replay belong to the caller.

## Fence a replacement

- `open` freezes settlement for an incident. `admit` permits one recapture, then holds arrivals in order. Identical redeliveries are idempotent. Run probes outside the lock.
- `acquire` compares the full captured head and grants a 30-second lease. Check `renewal_due` every 10 seconds and `renew` while staging. Use a monotonic millisecond clock and retain the latest fence across restarts. An expired lock cannot authorize a write.
- `block` names a conflicting survivor and leaves the original tip intact. On a clean replay, call `prepare` with the full ordered map and a unique intent ID. Persist the intent before entering the transaction. Retain the original recovery OID for at least 30 days.
- At the serialized write boundary, call `authorize` against authoritative head state. Persist the issued state and enforce the fence and expiry in the same authority as the single internal ref update. The host must atomically verify the old tip, pin its private recovery ref, replace the managed head and update the generation and intent record. Never target a user checkout or public branch.
- After success or interruption, call `reconcile` on the authoritative readback. A matching new tuple proves acceptance. The old tuple can be abandoned only after lease expiry. An unexpected tuple leaves recovery unresolved. Keep the intent and replay map in durable history.
- Call `projected` only after the matching step and outbox receipts are durable. Use `pending` and `drain` to integrate held proposals in order. `verified` unfreezes settlement only for the current fully proved tip with no pending arrivals. A failed proof leaves settlement frozen.

The model tests in `src/repair_tests.blood` exercise non-monotone breaks, ambiguous interactions, interrupted writes, lease expiry, ABA, buffered arrivals, and conflict handling. They do not test external transaction durability.
