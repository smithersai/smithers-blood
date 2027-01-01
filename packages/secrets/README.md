# Secrets policy and streaming redaction

Run `blood test --engine native` from this directory with Blood 0.0.30 on macOS or Linux. The fixtures use synthetic values and in-memory vault layers.

## Bind and decide

`decode_binding` accepts a JSON object with an uppercase environment variable name, one to sixteen lowercase DNS hosts and an optional nonempty list of permitted methods. It rejects unknown keys and explicit null methods. Pair the declaration with a scoped placeholder using `bind`.

```blood
let binding = secrets.decode_binding(r#"{"name":"TEST_TOKEN","hosts":["api.example"],"methods":["GET"]}"#)?
let placeholder = secrets.derive(key, "run-1", binding.name)?
let rule = secrets.bind(binding, placeholder)?
let policy = secrets.Policy { secrets: [move rule] }
let allowed = secrets.decide("GET", "https://api.example", headers, policy)?
```

Supply a redacted signing key and request headers. Only `secrets.headers(allowed)` are eligible to forward. Decisions reject duplicate placeholders, enforce the header budget before filtering, and remove connection-nominated fields.

Under a `secrets.Vault` layer, call `secrets.prepare(allowed)` before forwarding. It resolves each policy binding once, verifies every value and fails the entire operation if any is missing or invalid. The resulting `values` stay redacted and follow first placeholder occurrence in the request. The `response` scrubber masks every value in the accepted policy, including bindings for other hosts. The narrower `resolve(allowed)` only looks up requested values. `response_scrubber(allowed)` is available when only masking is needed.

## Scrub a reply

Use `secrets.scrub(filter, text)` for a complete UTF-8 message. For a stream, create one state per body, forward only returned bytes and consume the state once at the end.

```blood
let state = secrets.stream(prepared.response)
for chunk in chunks {
    let ready = secrets.feed(mut state, chunk.view_of())
    output.push_bytes(ready.view_of())
}
let tail = secrets.finish(move state)
output.push_bytes(tail.view_of())
```

Each feed releases bytes up to the first unfinished candidate. A complete short match waits if a longer one is still possible. Finishing settles shorter matches and flushes unmatched prefixes. Chunk boundaries can fall inside UTF-8, percent escapes, JSON escapes or base64. Preserve the returned bytes until decoding as a continuous stream.

`scrubber(targets)` enforces header value constraints of 8 through 16384 printable ASCII bytes without surrounding spaces. `check_bytes` also diagnoses invalid UTF-8. For ordinary diagnostic text, `text_scrubber(targets)` accepts Unicode and skips empty targets. That constructor does not authorize values for headers. Very short targets can mask unrelated text, particularly in base64.

This library provides policy and redaction primitives. Callers own HTTP transport, header substitution, audit persistence, decompression and key rotation. Scrubbing recognizes literal, percent or form, JSON, and standard or URL-safe base64 echoes at all three byte alignments. It cannot guarantee masking of transformed or truncated values. Use trusted, non-sensitive replacements.
