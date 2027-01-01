# CI factory API

This Blood package defines 20 operations, 22 event types and 25 named records. Each request, response and event is checked using the same [declarations](src/definitions.blood) that generate the public JSON Schemas. Schema inspection never opens a repository, reads local state or grants access.

Use the [typed client](CLIENT.md) with an in-memory or SQLite backend. The [HTTP and event stream adapter](HTTP.md) takes its authenticated identity and transport from the host.

The [webhook adapter](WEBHOOKS.md) signs event payloads, verifies deliveries and schedules retries through host-provided services.

## Inspect and validate

Build `blood build ci.main -o dist/smithers-ci` at the workspace root.

```sh
dist/smithers-ci factory schema
dist/smithers-ci factory schema input configure
dist/smithers-ci factory schema output queue
dist/smithers-ci factory schema body Proof

printf '%s\n' '{"key":"daily","rev":0,"patch":{"coldHours":12}}' |
  dist/smithers-ci factory validate input configure
```

A valid request prints `[]` and exits 0. Validation issues exit 1. Usage errors and transport failures exit 2. For example, a queue page with `{"limit":101}` reports `[{"path":"/limit","message":"is too large"}]`. The wire format accepts UTF-8 JSON. Policy and tool definitions live in Blood.

| Grant | Methods |
| --- | --- |
| read | status, inspect, queue, repairs, repair, cacheSignals, cacheSilences, settings, operation, events |
| attach | attach |
| run | sync, verify |
| queue | enqueue, withdraw |
| repair | retryRepair |
| manage | configure, hint, unsilenceCache, detach |

`ci.api.tools(grants)` returns only the matching tools. A host still has to check the caller's grant for every operation. Use `input`, `output` or `body` for a single draft 2020-12 schema including only the referenced definitions. Definition order follows first discovery in a depth-first traversal to keep serialized tool pages byte-compatible. The six fixed resources and four templates use the `smithers-ci://current/` prefix.

## Trust boundary

`validate_input`, `validate_output` and `validate_body` check types, required fields, closed records, exact variant membership, integer bounds and Unicode scalar lengths. Missing signals produce the abstention reason `missing_signals`. Every required check remains in the plan.

[Semantic checks](src/semantics.blood) also require count totals to balance, integrated changes to end at their tips, fresh passes to have passing attempts, and proofs to match verified revisions. A proof's shape alone cannot authenticate it.

For bounded work the adapter accepts at most 8 MiB per value, rejects duplicate keys and broken surrogate pairs, caps traversal at a million checks and returns up to 64 issues. Paths longer than 1,024 bytes collapse to the root. These limits are deliberate ingestion differences from in-memory JavaScript validation.

## Reproduce the comparisons

```sh
blood test --engine vm packages/ci/api/src/
blood test --guard --engine native --all-reaching packages/ci/api/src/
python3 test/wire_e2e.py dist/smithers-ci
```

The installed test checks independently computed digests for the catalog and every named schema. To compare directly with a source tree that includes the matching Smithers factory and test fixtures, run `bun --no-install --no-env-file packages/ci/api/test/compare.ts dist/smithers-ci /path/to/smithers/packages/ci`. It compares the exported objects and complete diagnostic arrays, including invalid input, read results and events.

The optional `verify.speculative` boolean requests a check that cannot advance a head. It requires the same run grant as ordinary verification. Omitting the field preserves the original contract. A host without a trusted runner must report the check as unavailable. The schema and MCP page digests were regenerated from Smithers `ab9230be`.

## Drive an MCP session

Start with `mcp.Options` and a [line reader](src/mcp_lines.blood). The default grant is read-only. Pass each byte chunk to `push_bytes` and each completed line to [receive](src/mcp.blood). Write a `Reply` once with a trailing newline. A `Silent` result has no response. On `Dispatch`, run only the validated method and input on the call and return the same call with its outcome to `finish`. It validates host output and preserves notification semantics.

Frames default to 1 MiB. The reader discards an oversized frame through its newline and resumes on the next one. [Partition tests](src/mcp_tests.blood) cover UTF-8 split inside a character, malformed text, duplicate keys and bounded buffering. [Reference cases](src/mcp_oracle_tests.blood) pin negotiation, discovery pages for three grant sets, resource routing and errors. The host owns the transport, identity and grant policy.
