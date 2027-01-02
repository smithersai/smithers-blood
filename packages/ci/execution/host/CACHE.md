# Cache triage and quarantine

The `ci.execution.cache` host runs the cache portion of the Layer 1 reducer over an initialized private SQLite journal. The host supplies an authenticated advisor, an independent shadow runner and the cache backend. No command, credential, deployment or external service is configured here.

A hit can contradict an earlier publication even when the producer reports no error. The [chain reducer](../../chain/README.md#detect-a-contradictory-hit) records that evidence before revoking the proof. The quarantine worker uses the recorded diagnosis and admission epoch to reconstruct the original request after restart. An overridden efficiency signal cannot authorize advice. [SQLite regression tests](src/cache_quarantine_tests.blood) exercise the restart and repeated drain.

## Choose one path for each observation

* For ingestion, call `record_lookup(db, directory, lineage, lookup)?`. It commits the lookup, facts and pending work together and returns the transition. It requires no advisor or cache connection. A worker can call `settle_cache` later, including after reopening the database. This explicit split takes the place of a detached TypeScript fiber.
* For a measurement, call `cache_step` directly. It records the observation, drains an ordered snapshot of the cache queue and checks the fence again. Handle a refusal as a failed measurement. Never promote the preliminary transition from ingestion.

```blood
let options = ci.execution.cache.CacheOptions { issuer: "host" }
let facts = ci.execution.cache.settle_cache(db, directory, lineage, options)?
```

```blood
let step = ci.execution.cache.CacheStep {
    lineage: lineage.clone(), issuer: "host", lookup: lookup.clone(),
}
let facts = ci.execution.cache.cache_step(db, directory, step)?
```

The caller supplies the journal services (`smithers.sqlite.Native`, `std.Unsafe`, `std.mem.Arena`, `std.sys.Fs`). Both calls also need `Advisor`, `Shadow` and `Quarantine`. Bind the authenticated identity through `Advisor.issuer()`. For advice it must match the requested issuer and hold the corresponding grant on this line. Only the three cache demands are consumed. A probe or verification raised by the same transition stays queued.

## What can establish a fix

`Advisor.propose_fix` returns raw JSON containing a drop list and rationale. The strict decoder rejects extra or duplicate fields. A list must contain 1–16 uppercase input names matching `[A-Z_][A-Z0-9_]{0,63}`. Rationale length is 1–500 UTF-16 code units. For example, `{"drop":["CI_BUILD_URL"],"rationale":"Unused by the compiler"}` proposes changing a key, with no control over the target or process.

The host chooses the target from the open case. `Shadow.inputs` returns its actual key inputs. `Shadow.run` must independently isolate the target, run it with exactly the supplied inputs and return a nonempty output digest. Duplicate or absent names fail the structural check. The host compares a baseline, two perturbations of each named input separately and one cold run without those inputs. It also measures the change in repeat hits across four sample keys. The reducer requires every check and a positive gain before changing the target's toolset. This is sampled evidence, with no guarantee for untested input values.

Only the checked reply is journaled. Raw proposals, shadow inputs and outputs stay out of effect records. Judgment rationale and model identity are evidence and can be persisted, so supply only public, safe text. A service outage or an unresolved advisor claim yields unavailable evidence. Neither creates a silence.

## What releases a quarantine

`acknowledged(db, lineage)?` checks the durable barrier without driving a backend. `require_quarantined(db, directory, lineage)?` retries only fences using `Quarantine`, then applies the same check. Callers must check the barrier around cache-dependent work. A malformed pending row blocks delivery.

Implement `Quarantine` as a durable, idempotent operation keyed by the request. Alternatively, provide `Quarantine.AllLayers(move layers)` over `Backend`. List every serving ledger and every conditional cleanup store in the trusted `Layers` configuration. The adapter fences each affected key and the generation on all ledgers before any cleanup. A changed writer survives a conditional cleanup. An empty key list still fences the entire generation. Finally the adapter advances the partition and rereads its generation. Backend operations must survive interruption, repeat safely, and preserve the current generation if another writer already advanced it. An already opened generation for this request is sufficient on retry.

| Refusal | Required behavior |
| --- | --- |
| `quarantine_pending:N` | Keep work blocked until all pending fences have completed. |
| `quarantined_read:N` | Discard this observation, even if settlement succeeded. Read again under the new generation with a fresh attempt. |
| `duplicate_lookup` | The measurement path conservatively refuses an identical read on replay. Raw ingestion retains the reducer's duplicate fact. |
| Journal conflict | Reload the committed line and drain pending work again. Never infer completion from an interrupted call. |

The first settled effect wins. The state, facts and queue acknowledgement are committed in one transaction after the call. If acknowledgement is interrupted, the next worker validates and applies the stored result without repeating the external operation. An interrupted quarantine with no settled receipt must resume at the backend under its original key.

Run `blood test --guard --engine native packages/ci/execution/host/src` from the workspace root. The [shadow tests](src/cache_shadow_tests.blood) compare nine replies against TypeScript. The [advisor](src/cache_advisor_tests.blood), [quarantine](src/cache_quarantine_tests.blood) and [layer](src/cache_layers_tests.blood) tests cover SQLite restart, aborted acknowledgements, tampered demands, service failures and fence ordering.
