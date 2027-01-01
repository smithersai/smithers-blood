# CI webhooks

`ci.api.webhook` implements the signing, verification and retry rules from
[Webhooks.ts](https://github.com/smithersai/smithers/blob/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/ci/src/api/Webhooks.ts).
The package has no ambient capabilities. The caller supplies the clock,
signer or verifier, and any delivery host.

## Send an event

For a single request, supply `Signer` and call
`delivery(event, delivery_id, now_seconds)`. Pass a typed event or
`std.json.Value`. The result contains the exact JSON body to transmit and
all five headers. Send the body unchanged.

For scheduled retries, keep one `State` per delivery. The following
fragment assumes the host provides `ci.api.webhook.Host` and a redacted
signing key.

```blood
let state = ci.api.webhook.start(event, delivery_id)?
let decision = provide { ci.api.webhook.Signer.Hmac(move key) } {
    ci.api.webhook.attempt(mut state, now_ms)?
}
```

`start` validates the public `Event` schema and stores the encoded body and
delivery ID. Outbound IDs must be nonempty printable ASCII without leading
or trailing spaces. Outbound timestamps must fit the receiver's one to
twelve decimal digits. These checks reject invalid host inputs before a
send. A signing failure leaves the attempt count unchanged.

Each due `attempt` signs the same bytes and ID with the current timestamp.
`Host.send` owns the trusted destination, enforces a 10-second timeout,
disables redirects and returns the status and elapsed milliseconds. Use
`.None` for a timeout or a missing response. A response arriving after the
deadline counts as a timeout.

* `.Done` ends delivery on any 2xx response.
* `.Retry { after_ms }` schedules another call after the wait. Timeouts,
  408, 429 and statuses at least 500 use waits of 1 minute, 5 minutes,
  30 minutes, 2 hours and 12 hours. Waits start at response time. An
  early poll returns only the remaining wait and sends nothing.
* `.Park` ends delivery on other failures or after six unsuccessful
  attempts. Polling either terminal state sends nothing.

The state is in memory. A host that already owns a persistent outbox can
use `delivery` and `after_attempt(one_based_attempt, status)` independently.
The host owns persistence, scheduling and deduplication.

## Verify a delivery

Construct `Received` from the signature, timestamp and delivery ID headers
and the original UTF-8 body. Supply `Verifier` and call
`verify(received, now_seconds)` before parsing the body. Enforce transport
size limits when reading the request. Apply the public event validator and
deduplicate the delivery ID before processing an authenticated event.

`Signer.Hmac` and `Verifier.Hmac` accept separate `std.Redacted<str>` values.
They use `std.crypto.hmac_sha256` over the UTF-8 bytes of
`timestamp.deliveryId.rawBody`. The receiver compares all comma-separated
`v1=` candidates with `std.crypto.ct_eq` to support key rotation.
Malformed headers take precedence over expiry. The tolerance is 300 seconds
in either direction, inclusive. A fresh signature that does not match
returns `.Mismatch`. A missing key service fails with `Error.Unavailable`.

## Reproduce the comparison

From the repository root, run the native tests. For the optional comparison
pass a trusted Smithers checkout of `ab9230be5db1`. The reference script uses
public example inputs and compares the same four transcript hashes as the
native tests. It also checks each HMAC fixture with Node's crypto API.

```sh
blood test --guard --engine native --all-reaching packages/ci/api/src/webhook*.blood
blood test --asan --engine native --all-reaching packages/ci/api/src/webhook*.blood
bun --no-install --no-env-file packages/ci/api/test/webhook_compare.ts /path/to/smithers/packages/ci
```
