# Sign and admit v4 proofs

The Stage 7 functions in [proof_signing.blood](src/proof_signing.blood) are pure. A host supplies the line’s signing policy from its own trusted configuration for **each** admission and replay. Do not construct that policy from a candidate, command input, a checkpoint or an event. The package has no I/O capabilities.

## Trusted host example

This example sets up one required issuer. The arguments to `required` come from the host. Keep key material redacted at this boundary. The issuer builds its proof from real observed results, then calls `issue` before putting the signed proof into the measurement reply. The receiver authenticates the envelope and uses the reducer below.

```blood
namespace example;

pub fn required(issuer: str, key_id: str, move material: std.Redacted<str>)
    -> ci.chain.proof.ProofSigning fails { ci.chain.proof.SigningError } {
    let key = ci.chain.proof.SigningKey.new(issuer, key_id, move material)?
    ci.chain.proof.ProofSigning.new(true, [move key])?
}

pub fn issue(observed: ci.chain.proof.Proof, key: ci.chain.proof.SigningKey)
    -> ci.chain.proof.Proof fails { ci.chain.proof.SigningError, ci.chain.EncodingError } {
    ci.chain.proof.sign(observed, key)?
}

pub fn ingest(state: ci.chain.core.State, event: str, policy: ci.chain.proof.ProofSigning)
    -> ci.chain.core.Transition fails { ci.chain.EncodingError } {
    ci.chain.derive.reduce_wire(state, event, policy)?
}
```

Use `proof.decode_proof(text)` for original proof bytes. It checks the strict v4 schema, including optional fields that may be absent but cannot be null. `proof.complete(p, current, policy)` and `proof.denials(p, current, policy)` take a trusted `Current` built from the accepted line. For direct promotion supply `heads.promote(state, proof, policy)`. During ordinary and repair measurements supply `derive.reduce(state, event, policy)` or `derive.reduce_wire(state, event_json, policy)`.

## Keep issuer IDs with a line

For a new line, set `core.LineInit.signing` to `.Some(proof.LineSigning { required: true, keys: [proof.LineKey { issuer: "host", key_id: "ci-v1" }] })`. This is the public policy from [Stage 7 at 1737ced2](https://github.com/smithersai/smithers/tree/1737ced2cff41827520e37a5a20c4cef7bb518ce/packages/ci). Canonical checkpoints store only the requirement and issuer/key-ID pairs. Unconfigured lines omit the field, preserving their previous canonical bytes and digests. Use a trusted line initializer and an authenticated journal. Never let a proof choose its own verification context.

[Admission](src/line_signing.blood) permits a key only if the trusted host has it and the recorded policy names its exact issuer and ID. A missing recorded policy leaves the host policy in force. Signing is required if either requires it. An empty list on a required line therefore prevents all promotion. Use `heads.current_for` to carry the recorded policy into independent `complete` and `denials` checks. A direct `verify` checks only the supplied verifier and the signature.

[Reducer tests](src/derive_v4_line_signing_tests.blood) cover omitted and malformed policy fields, an unlisted key held by the host, an unrelated issuer and rejected failure attribution. The [restart test](../execution/host/src/verify_line_signing_tests.blood) reopens the journal and resolves a held proof with a separately supplied key. Summary-only verification rounds cannot revalidate lines with a recorded policy.

## Policy and admission

| Proof | Required signing | Optional signing |
| --- | --- | --- |
| Both fields omitted | `missing_signature` | Signature check passes |
| Only one field present | `missing_signature` | `missing_signature` |
| Unconfigured issuer and key ID pair | `unknown_key` | `unknown_key` |
| Configured pair with a different tag | `invalid_signature` | `invalid_signature` |
| Matching tag from the configured pair | Signature check passes | Signature check passes |

The existing trailing-argument default `ProofSigning.legacy()` is equivalent to `ProofSigning.new(false, [])`. This preserves legacy unsigned lines while making every claimed signature ineligible without a matching verifier. The upstream `undefined` policy skips verification even on signed proofs. Blood deliberately omits that mode. A required policy with no keys admits no proofs, including the first one. When a required policy is unavailable the host must stop or use the empty **required** policy. It must never fall back to the unsigned default.

`SigningKey.new` rejects empty issuer, key ID or material. `ProofSigning.new` rejects duplicate issuer and key ID pairs. Give rotated keys distinct IDs. `sign` requires the key’s issuer to match the observed proof and replaces any old key ID, content ID and signature. Configuration failures are typed `SigningError` values and never carry material. Neither the private key nor the host verifier derives JSON. The redacted wrapper limits accidental exposure and does not guarantee memory erasure.

The content ID is the canonical digest of all proof fields except `id` and `signature`. It includes `issuerKeyId` when present, so signing changes the ID. `sign` applies `std.crypto.hmac_sha256` to the UTF-8 text of this lowercase hexadecimal ID with the UTF-8 key. The tag is 64 lowercase hex digits. `verify` recomputes the ID from the body and compares tags with `std.crypto.ct_eq`. It reports `Option<SignatureDenial>` only. The independent `content_addressed` predicate checks the supplied ID. A matching tag alone cannot validate a receipt or make the issuer eligible.

Signature failures appear under `issuer_authenticated` after the issuer capability check. They block promotion and failure attribution. Once a valid measurement envelope has settled, failed re-verification leaves a repair in conflict. An undecodable proof leaves the pending measurement unchanged. A valid signed result must still meet the original subject, freshness, provenance and revocation checks.

## Host integration and replay

Local hosts default to the legacy policy. The [signed host guide](../execution/host/SIGNING.md) shows how to supply the active issuer, retain older verification keys and replay a signed measurement. A terminal summary has no proof. Use `op` to read its historical status. A repeat cannot admit a summary as fresh signed evidence.

When enrolling a signed line, complete these steps.

1. Pin the trusted policy for that line and epoch, authenticate the sender and authorize the issuer. Supply the same policy after restart and for historical replay. A journal stores public proofs, events and projected records. It cannot recover verifier configuration.
2. At [measurement issuance](../adapters/src/build_replies.blood), sign the checked proof **before** constructing the evidence answer. Saved replies and replays must retain that exact identity. At [explicit receipt reconstruction](../execution/explicit/src/host_evidence.blood), compare against the signed expected proof under the original issuer key.
3. Use the same policy for promotion, rechecks and attribution in [verify](../execution/host/src/verify_flow.blood), [audit](../execution/runner/src/audit.blood) and the [factory integration](../src/factory_runner.blood). The reducer’s `Verified` training event is a separate trusted host event. Emit it only after validating attribution. The [local read model](../local/src/measurements.blood) projects the result supplied by the host.
4. Rebuild trust when migrating an unsigned history. A `ProofRecord` indexes prior admissions for reuse and revocation. It cannot retroactively assert a signature on an old result. Start a fresh trust history or independently verify earlier evidence before treating it as signed.

## Reproduce

Run from the workspace root using Blood 0.0.30.

```sh
blood test --guard --engine native -k 'Stage 7' packages/ci/chain/src
blood test --guard --engine native packages/ci/chain/src
```

The [offline differential](test/signing_reference.py) also builds an isolated consumer depending only on `ci.chain` and compiles the example on this page. It needs Smithers `1737ced2cff41827520e37a5a20c4cef7bb518ce` at `packages/ci` with Effect 4.1.1 already available in its `node_modules`, Python 3 and Bun. File hashes are checked before the script runs the upstream pure functions. All material is from the public synthetic fixtures. The runner neither installs packages nor loads an environment file.

```sh
python3 packages/ci/chain/test/signing_reference.py "$SMITHERS/packages/ci"
```

The [reference cases](test/signing_reference.ts) compare exact signed proofs, strict decoding, projected records, reasons and ordered denials for required, optional and legacy policies. The native [replay cases](src/derive_v4_signing_tests.blood) exercise first promotion, failure attribution, fresh repair, revocation and serialized replay with a newly supplied policy.
