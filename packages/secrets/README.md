# Secrets policy

Run `blood test --engine native` from this directory with Blood 0.0.30 on macOS or Linux. All examples use synthetic values and need no host capabilities or live vault.

Issue a scoped placeholder with `derive`, bind it to exact lowercase DNS names and methods, and call `decide` before resolving any names. On success, only `headers(allowed)` are eligible to forward. Supply a `Vault` layer to `resolve` to get the validated values in binding order. An invalid binding or unavailable value fails the operation. Use `scrub` on complete UTF-8 messages before logging. The tests exercise raw, escaped and base64 text.

This is a policy and redaction library. There is no HTTP transport, header substitution, durable audit writer or streaming scrubber. Enforce those boundaries separately. Calling the text scrubber independently on partial chunks can miss matches split across chunks. Validation rejects duplicate placeholder bindings and enforces the header budget before filtering.
