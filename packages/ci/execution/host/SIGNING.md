# Signed measurements on a local host

Use a required [proof policy](../../chain/SIGNING.md) when the host controls both the issuer and the verifier. Install it in trusted Blood code. The CLI, repository, plan, operation, engine job and summary supply no signing authority. The existing local comparison demo remains unsigned by default.

## Configure one line

The host supplies the issuer and key ID and passes redacted material directly to [Attestation.required](../../adapters/src/build_attestation.blood). The active key signs new observations and verifies them. Additional retained keys can verify older issuances. This example rotates to a new key while keeping the old proof verifiable.

```blood
let previous = ci.chain.proof.SigningKey.new(issuer, previous_id, move previous_material)?
let host = ci.adapters.build.Attestation.required(issuer, active_id, move active_material, [move previous])?
let options = ci.execution.runner.Options {
    issuer: issuer.clone(), platform: platform.clone(), attestation: host.clone(),
}
let signing = host.policy()
provide {
    ci.execution.runner.LookupSink.Journal(directory.clone()),
    ci.execution.runner.BuildRunner(repo.clone(), move options),
} {
    ci.execution.verify.verify_once(db, directory, lineage, signing)?
}
```

This fragment assumes a trusted runner `Engine`, private checkout and SQLite providers. Omit the fourth constructor argument on first use. A required host must stop if configuration fails. Keep the issuer, policy and trust history pinned for the line. Configure a different key ID for every rotation and retain the original verification keys for as long as prior work can be replayed. A prior unsigned history requires a fresh trust history or independent verification before treating that history as signed.

Use `host.policy()` on each call to `verify_once`, `leapfrog` or `Verifier.kick`. Concurrent kicks for a line join a single owner. Use one policy per owner and lineage. Stop the owner before rotating it. The factory host passes the same `host` as `ci.execution.explicit.Approval.attestation`, then passes `host.policy()` as the **second** argument to `ci.measured_command`. This final check applies independently to successful and failed observations. The comparison host accepts only its installed local issuer. See the [fixture-only CLI](../explicit/test/signing_cli.blood.in).

## What survives replay

| Path | Durable evidence and behavior |
| --- | --- |
| [Verifier](src/verify_flow.blood) | The adapter signs the checked proof before the evidence answer is built. A settled answer retains the public signature, key ID and proof ID. On restart the verifier rechecks the original answer and current request before it publishes the head or training labels. |
| [Audit](../runner/src/audit.blood) | A saved speculative answer is checked again under the supplied policy. An unrecognized signature gives an incomplete result with an issuer denial. The audit never promotes or teaches. |
| [Explicit comparison](../explicit/src/host_evidence.blood) | Reconstruct the exact body from the immutable receipt and batch, include the original key ID and verify the saved signature. A changed active key never rewrites an old proof. A missing verifier causes `comparison:proof`. |
| [Legacy round](src/verify_round.blood) | Summaries lack a proof link. A configured host or recorded line policy receives `verifier:proof_links_required` before claiming or replaying a round. Use the measurement verifier instead. |
| [Factory command](../../src/factory_trusted.blood) | A repeated terminal operation holds a projection. With a configured policy the command reports `incomplete` and exits 3 without dispatching again. Read historical status with `smithers-ci op ID` or `smithers-ci op --key KEY`. |

A missing, unknown or invalid signature returns `Denied` with a typed issuer reason from the verifier. The settled reply and pending request remain together. No promotion, incident or classifier label is committed from that denial. Once the correct verifier is installed, retry the same pending measurement. A genuinely unsigned reply cannot satisfy required signing. Reconcile it under the host's recovery procedure instead of downgrading the policy or dispatching the job again. An unknown execution outcome still requires explicit reconciliation.

This integration supplies no credential source, historical key store or automatic enrollment. Hosts provide these outside the journal. The attestation and verification configuration have no JSON representation. Redaction does not guarantee memory erasure.

## Reproduce the offline checks

Use Blood 0.0.30 and the workspace’s pinned dependencies. The signed CLI check uses a temporary source copy, the existing two-commit synthetic comparison fixture, Git, SQLite, the operating system’s `/usr/bin/cmp` and a public synthetic test key. Each command runs in a fresh process. Python independently recomputes the three proof IDs and HMAC tags from the settled SQLite answers, checks that the synthetic material stayed out of persisted data, and compares receipt bytes and event sequences across repeated operations. The helper never starts a live provider.

```sh
blood test --guard --engine native -k 'Stage 7' \
  packages/ci/adapters/src/build_attestation_tests.blood \
  packages/ci/execution/host/src/verify_signing_tests.blood \
  packages/ci/execution/runner/src/signing_tests.blood \
  packages/ci/execution/explicit/src/host_signing_tests.blood \
  packages/ci/src/factory_signing_tests.blood
python3 -B packages/ci/execution/explicit/test/signing_cli.py
```

The [restart tests](src/verify_signing_tests.blood) interrupt projection after settlement, reopen SQLite under a different verifier and recover with the matching policy. The [audit tests](../runner/src/signing_tests.blood) and [receipt tests](../explicit/src/host_signing_tests.blood) exercise key rotation, measurement provenance and signed failures. The [factory tests](../../src/factory_signing_tests.blood) check independent admission and historical operation replay.
