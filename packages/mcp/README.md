# MCP tool client

`smithers.mcp` ports the tool session in
[Smithers `@smthrs/mcp`](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/mcp).
The package has no system capabilities. The host selects a transport,
decides which tools may run and owns the lifetime of each connection.

Add `Dep { name: "mcp" }` to a Blood package. The following example
discovers one read-only CI tool, invokes its projected name and always
closes the connection.

```blood
priv fn show_settings() -> smithers.mcp.ToolResult needs { smithers.mcp.Transport, smithers.mcp.Authorize }
    fails { smithers.mcp.Error } {
    let select = smithers.mcp.ProjectionOptions { include: .Some(["ci_settings"]) }
    let client = smithers.mcp.connected(smithers.mcp.Options { server: "factory" }, select)?
    defer smithers.mcp.close(move client)
    client.invoke("mcp/factory/ci_settings", std.json.object().finish())?
}
```

[The complete external consumer](test/ci.blood.in) installs a transport
backed by `ci.api.mcp.frame` and `ci.api.mcp.finish` in memory and grants
`Authorize.Only("factory", ["ci_settings"])`. It uses a synthetic settings
outcome. It never launches a process, contacts a server or runs a CI job.
From the workspace root, run the example and its integration tests with

```sh
python3 packages/mcp/test/consumer.py
```

## Own the session

Implement [`Transport`](src/model.blood) in a trusted host. Keep that same
layer installed from acquisition through close. Map the validated server
label to an already authorized peer. A label is never a command, URL or
credential. The calling application owns physical endpoint policy,
authentication, byte buffering outside the client and teardown.

| Operation | Host contract |
| --- | --- |
| `open(server, timeout_ms)` | Return an opaque live handle. An acquisition failure must leave no resource open. |
| `write(channel, frame, timeout_ms)` | Admit exactly one complete UTF-8 JSON frame including LF. Preserve ordering. |
| `read(channel, max_bytes, timeout_ms)` | Return up to the requested bytes. A chunk can end inside a scalar or contain several lines. Empty bytes mean EOF. |
| `now_ms()` | Return monotonic milliseconds. The host must also enforce the remaining time on every blocking operation. |
| `close(channel)` | End the session and release the handle. |

`connect(options)` offers protocol `2025-06-18` with Smithers client
version `1.0.0-rc.31`. It also accepts `2025-03-26` and `2024-11-05`.
It verifies the tools capability, sends `notifications/initialized` and
follows `tools/list` cursors. A repeated cursor, duplicate tool name,
unsupported protocol or malformed schema fails acquisition and closes
the acquired handle. Discovery is a snapshot. Open a fresh session to
observe changed tools.

The linear `Client` has one outstanding request at a time. Its mutable
call methods serialize access to a single request-id sequence. Use
`defer smithers.mcp.close(move client)` immediately after acquisition.
A malformed tagged reply, conflicting replies in one received batch,
a transport failure or exhausted input budget invalidates the session.
The deferred close releases the Blood value without double-closing
the transport.

Noise, notifications and unknown reply IDs spend input budget. A server
`ping` gets an empty result. Other server requests receive method-not-found.
A server request can have the same ID as a pending client request. A
partial response begun under an earlier request cannot fulfill the next
one. Timeouts and explicit cancellation make a single best-effort
`notifications/cancelled` write with a 1 ms deadline. There is no automatic
retry. An interrupted remote operation might already have taken effect.

## Choose and authorize calls

* `client.tools()` returns owned descriptions and schemas in discovery
  order. `client.call_tool(name, arguments)` addresses an offered raw name.
* `mcp(client, selection)` returns detached binding metadata. Its include
  and exclude filters ignore unknown names. Changing this view does not
  change authority on an existing client.
* `connected(options, selection)` checks that every requested include and
  exclude name was offered. It removes excluded tools from both raw and
  projected dispatch. Omitted include means all offered tools, an explicit
  empty list means none, and exclusion wins. An empty explicit prefix is an
  error here. The default prefix is `mcp/<server>`.
* `client.invoke(flow_name, arguments)` requires the exact projected name.
  Both call methods need an `Authorize` service. `Authorize.Deny` denies
  every invocation. `Authorize.Only` matches the server label and exact
  raw tool name. A host can additionally inspect the tool declaration
  and the validated JSON snapshot with a custom `allow` implementation.
  Only that same snapshot is serialized for the request.
* Each projected flow claims all 21 upstream capability families, broad
  reads and writes, serialized conflicts and irreversible effects. These
  declarations describe possible effects. Server hints and advertised
  schemas grant no permission. The adapter provides the binding metadata
  and typed invocation path. A registry or scheduler must be supplied
  separately.

Tool names must be NFC, fit one path segment and meet the Smithers
Unicode rules. Invalid names fail discovery. The
description filter removes invisible controls except tab and LF.
Treat all descriptions, input documents and returned content as
untrusted data. The input schema must be an object with `type: "object"`.
It is presented to callers. The client requires JSON object arguments,
but does not enforce the server's entire input schema.

## Interpret results

A valid tool response returns `ToolResult` even when `is_error` is true.
Check that field before treating the operation as successful. A result
must contain a content array of objects or an object-valued
`structuredContent`. A successful tool declaring an output schema must
supply structured content. The compiled validator supports type unions,
integer checks, structural enums, required own properties, nested
properties and array items. Other keywords, including `$ref`, `oneOf`
and numeric bounds, are ignored to match the upstream subset.
Tool-reported failures skip the success schema.

Typed errors distinguish startup, closure, timeout, protocol failure,
missing tools, remote RPC failures and invalid responses. The Blood host
also reports `permission_denied` and `cancelled`. Error messages withhold
remote error text, diagnostic data and argument paths. No private
diagnostic channel is installed. Successful content and tool-reported
error data are returned unsanitized.

## Bounds and transport scope

| Limit | Default |
| --- | --- |
| Initialization, notification and each discovery request | 10 seconds each |
| Tool request, including interleaved server traffic | 120 seconds |
| Inbound and outbound frame | 1 MiB each, outbound includes LF |
| Catalog | 256 tools, 32 pages, 128 UTF-8 bytes per tool name |
| Description plus input schema | 64 KiB per tool, 1 MiB aggregate |
| Retained output schemas | 4 MiB aggregate |
| Incoming exchange | 16 MiB, 4,096 messages, 32 server requests |
| JSON | 128 containers, 100,000 values. Arguments reserve two containers for the RPC envelope. |
| Output validation | 1,000,000 work units per result, counting node visits and repeated property-name lookups by byte |

Options are positive safe integers. The fixed JSON and validation
limits protect native traversal. The shared canonical encoder also
limits a schema or enum comparison to 4 MiB of encoded JSON.
The Blood byte-stream client rejects invalid UTF-8, duplicate object
members, unpaired surrogate escapes, invalid numeric spellings and
ambiguous replies. These checks and the exchange and schema work
budgets are deliberately stricter than the TypeScript stdio adapter.

The package implements the serial, newline-framed tool protocol over an
injected byte stream. It does not ship a process launcher, HTTP or SSE
transport, authentication provider, concurrent request multiplexer,
prompt or resource client, or model integration.

## Verify offline

With Blood 0.0.30 and an ASAN-capable compiler, run

```sh
blood check --all-errors packages/mcp
blood lint packages/mcp
blood test --engine native --guard --all-reaching packages/mcp
blood test --engine native --asan --all-reaching packages/mcp
blood test --engine native --guard --seeds 0:128 -k 'generated byte cuts' packages/mcp
python3 packages/mcp/test/consumer.py
```

The independent consumer tests one-tool pages and 127-byte transport
chunks against the workspace CI server, comparing tool names and both
schemas for the read-only and full catalogs. It dispatches only the
synthetic settings read. The full catalog is inspected without invoking
any privileged methods.

The optional [differential harness](test/reference.py) uses a local
Smithers checkout containing `ab9230be5db134584945d7306f01fb7b9ed36cc0`,
Bun 1.4.5 and an already installed Effect 4.1.1. Run from a directory
where Bun can resolve Effect. The script reads pinned source with
`git show`. Its injected in-memory transport records the frames and
deadlines requested by the actual client. It captures the declarations
passed to the binding library without executing a workflow.

```sh
set -o pipefail
test_dir="$blood_repo/packages/mcp/test"
bun --no-install --no-env-file -e "$(python3 "$test_dir/reference.py" "$smithers")" \
  | python3 "$test_dir/differential.py"
bun --no-install --no-env-file "$test_dir/unicode.ts" \
  | cmp - "$blood_repo/packages/mcp/src/unicode_ranges.blood"
```

The temporary native test compares 109 session outcomes, 347 outbound
frames with their deadlines, and 65 RPC classifications. Only the
temporary differential test receives a filesystem grant to read the
recording. The generated Unicode ranges follow the pinned Bun runtime
and are distributed under [LICENSE.unicode](../../LICENSE.unicode).
