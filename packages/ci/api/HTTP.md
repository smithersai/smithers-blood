# CI HTTP and event handling

`ci.api.http` translates a complete request into one response, following
`packages/ci/src/api/Http.ts` at `ab9230be5db1`. The package has no ambient
capabilities and opens no sockets. A transport supplies the normalized
request target, bounded valid headers and body. The caller owns connection
lifetime, authentication, authorization, storage and delivery.

## Two host interfaces

For an injected `Host`, call `handle(request)`. The host assigns a request
ID, authenticates the request, and calls the appropriate public CI method.
Pass the exact bytes to the host with `authenticate(request, body)`.
Return `.None` for an unauthenticated caller. Otherwise
return an opaque principal ID. Only authentication receives the original
request and headers. The host must resolve grants from trusted state and
check access to the requested repository and line.

For a host with a borrowed database connection, use `route` and `finish`.

```blood
let request = ci.api.http.Request {
    method: "GET", target: "/api/ci/v1/repos/opencode/lines/main/events?limit=20",
    headers: [ci.api.http.Header { name: "Accept", value: "text/event-stream" }],
}
let exchange = ci.api.http.route(request, request_id, principal)
```

* `.Respond(response)` completes the request immediately.
* `.Dispatch(call)` carries the decoded `target`, method `name` and JSON
  `input`. Validate and execute against the selected line. Pass the same
  call and a `Reply` to `finish(call, reply)` after the transaction commits.
  Return `.Missing` for a line invisible to the caller, `.Failure { error }`
  for a domain refusal, or `.Success { value, rev }` using the current
  revision from the same transaction. The SQLite example in
  [the local tests](../local/src/http_tests.blood) uses `ci.local.exchange`
  inside `ci.local.update`. Follow the returned `Location` verbatim. The default operation ID includes the repository and line scope, and hosts may supply a different ID.

Both interfaces accept an origin-form path and query or a normalized
absolute HTTP(S) URL. For byte bodies use `handle_bytes(request, bytes)`
or `route_bytes(request, bytes, request_id, principal)` with the request's
text body empty. Supplying both sources is refused before dispatch. Writes accept an empty body or one JSON object up to
65,536 bytes. The transport should enforce this bound while collecting
the request. Invalid UTF-8, duplicate object keys and malformed path
escapes fail with HTTP 400. Host error bodies come only from the typed
reply or the router.

## Command and delivery rules

Path captures take precedence over query or body fields. On writes the
router always replaces `key` and `rev` with the values from `Idempotency-Key`
and `If-Match`. Missing headers become an empty key and revision -1 for the
command validator. Preserve the command layer's order of checks. An
authenticated retry with the same key and body can succeed after the line
has advanced. Another body under that key yields 409. A fresh key with a
stale revision yields 412 and `currentRev`.

JSON reads return 200 with a quoted ETag. Writes return 202, the current
ETag and the operation's Location. Every response sets `Cache-Control`
to `no-store`. For `GET /events`, an explicit `after` takes precedence over
`Last-Event-ID`. Accepting `text/event-stream` returns one page prefixed by
a 15-second retry directive. An expired cursor returns JSON with HTTP 410.
A transport keeping a stream open can send `sse_heartbeat` every
`heartbeat_ms` and format subsequent events with `sse_frame`. Invalid
event control fields or unsafe operation IDs cannot enter response headers
or stream control lines.

## Verification

Run the guarded tests from the workspace root. The optional reference
comparison uses a trusted source checkout at the pinned commit. It hashes
84 in-memory HTTP exchanges and checks the native test goldens. TypeScript
is only used by that reference comparison.

```sh
blood test --guard --engine native --all-reaching packages/ci/api/src/http*.blood
blood test --guard --engine native --all-reaching packages/ci/local/src/http_tests.blood
bun --no-install packages/ci/api/test/http_compare.ts /path/to/reference/packages/ci
```
