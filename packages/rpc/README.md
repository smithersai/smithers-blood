# Smithers RPC for Blood

`rpc` provides the shared Mythical, local language server, local application, health and refusal contracts from `@smthrs/rpc` at `ab9230be5`. The Blood client sends typed requests through caller-supplied services. It needs no filesystem, process, network or clock capability. The only package dependency is `canonical`.

Add `Dep { name: "rpc" }` to a Blood package and use the `smithers.rpc` namespace. This example runs in a separate consumer with `caps: []`.

```blood
priv layer LocalFixture: smithers.rpc.Transport {
    fn send(request: smithers.rpc.Request) -> smithers.rpc.Reply {
        assert request.method == .Get
        assert request.path == "/api/repos/demo/shop/mythical/items/ui%2F4"
        assert request.body.is_none()
        .Received(smithers.rpc.Response {
            status: 200,
            body: r#"{"id":"ui/4","state":"waiting","attempt":0,"runs":{},"dependsOn":[],"updatedAt":"now"}"#,
        })
    }
}

test "read a typed repository item" {
    let target = smithers.rpc.Repository { owner: "demo", repo: "shop" }
    provide { LocalFixture } {
        let item = smithers.rpc.item(target, "ui/4")?
        assert item.id == "ui/4" && item.state == .Waiting
        assert !smithers.rpc.settled(item.state)
    }
}
```

## Wire and routes

Use `smithers.rpc.decode<T>(raw)` and `smithers.rpc.encode(value)` for the contract boundary. The checks include nested refinements, required nullable keys, optional fields, positive and safe integers, account and path limits, and the strict language server request objects. Plain `std.json.decode` alone skips the refinements. Unsupported future stack, item, wiki and change-kind strings map to `.Unknown`. The other enumerations are closed. Generic JSON input is capped at 2 MiB and 100,000 value starts, rejects duplicate keys and invalid surrogate pairs, and uses the canonical package's additional limits.

`mythical_routes`, `route_template`, `route_method` and `mythical_route` describe the nine routes rooted at `/api/repos/{owner}/{repo}/mythical`. Each variable component uses ECMAScript `encodeURIComponent` punctuation rules. Exact empty and dot segments are invalid.

| Blood call | Method and suffix | Success |
| --- | --- | --- |
| `stack` | GET root | `MythicalStack` |
| `watch` | GET `/events` | `Watched` |
| `bootstrap` | POST `/bootstrap` | `Requested` |
| `configure` | PUT `/config` | `Requested` |
| `item` | GET `/items/{id}` | `MythicalItem` |
| `request_merge` | POST `/items/{id}/merge` | `MergeResponse` |
| `queue_todo` | POST `/todos` | `Queued` |
| `submit_lane` | PUT `/lanes` | `Requested` |
| `refresh_wiki` | POST `/wiki` | `Requested` |

A successful write acknowledges the HTTP request. Read the authoritative stack to observe completion. The merge helper sends `reviewed_head_sha` and the host must forward `Request.idempotency_key` as `Idempotency-Key`. It distinguishes a confirmation receipt from an item, following the pinned `ProductApi.ts` consumer. No helper retries. A missing reply, a 5xx, or an invalid expected success body can leave the write outcome uncertain. Inspect `Error` and reconcile state before resubmitting.

`hover`, `definition` and `diagnostics` use POST under `/api/lsp`. `servers` uses GET. They apply the public 64 KiB request cap and send a 5,000 ms timeout to the host, which must enforce it. A typed language failure is distinct from a successful response with no hover or diagnostics. `LspDiagnosticsMessage` covers push updates.

## Services and policy

* `Transport.send` receives only a relative request and returns `.Received(Response)` or `.Missing`. The adapter owns authority, deadlines, identity, response size limits and cancellation. No host implementation, token or external call ships here.
* `EventStream.open` supplies status and an error body on failure. A successful stream opens with HTTP 200 and an empty body. Each `next` yields a chunk of up to 65,536 bytes, end, or interruption. `watch` closes the stream on every exit after open. It re-reads the stack for every valid `mythical` notification, including repeated or older generations. The hint never replaces authoritative data. `Listener.update` returns false to cancel before another event. The defaults are 128 hints and 4,096 chunks. A limit or cancellation requires a new stream if more updates are needed.
* `read_event` also works on caller-owned bytes. Retain one `EventReader` across chunks, reset the cursor to zero for a new chunk, and continue reading the same chunk until its cursor reaches its length. Frames are capped at 65,536 bytes after CRLF normalization. Comments and unrelated event names are ignored. A framing or decoding failure invalidates the reader. Check `event_complete` at end of input.
* `refusal_of` maps the three pinned code tables, known and unknown codes, stated faults and origins, status fallback, plan fields and retry hints. Supply user-facing text explicitly. `stored_refusal` and `refusal_from_stored` preserve fields for replay. `may_auto_retry` is a policy hint, never an instruction to replay a write. The client uses fixed display text for generic refusals. Typed language server errors contain host-provided data.
* `parse_file_read_args` and `parse_file_list_args` implement the quoted file command languages. `file_read_card` projects caller-provided content, omitting binary bytes, clipping at 16,384 UTF-16 units and dropping live read metadata for a fixed revision. `file_list_card` accepts `RepoFileEntry` records, groups directories first and takes an explicit name comparator. Use `std.text.cmp` for byte ordering or supply the target locale's collation for JavaScript `localeCompare` parity. `listing_value` shows at most 400 entries. The file helpers never open paths. Card constructors assume typed source metadata and produce display records, without implementing a general card decoder.

The upstream package supplies schemas and helpers. The injected client and bounded SSE reader here are Blood adapters. The URL check uses `std.url.parse` and accepts HTTP(S) only. Browser-specific URL normalization and IDNA edge cases can differ. This port covers the contracts above, leaving unrelated terminal, agent, collaboration and other card families outside its scope.

## Verification

Run from the workspace root with Blood 0.0.30.

```sh
blood check --all-errors packages/rpc/src
blood lint packages/rpc/src
blood test --guard --engine native --all-reaching packages/rpc/src
blood test --asan --engine native --all-reaching packages/rpc/src
python3 packages/rpc/test/consumer.py
```

The independent oracle requires local copies of Smithers commit `ab9230be5db134584945d7306f01fb7b9ed36cc0`, Zod 4.6.7 and string-width 9.0.0 with their dependencies. Use Node 26 with native TypeScript support. No registry install is performed.

```sh
bash packages/rpc/test/reference.sh "$SMITHERS_CHECKOUT" "$ZOD_PACKAGE" "$STRING_WIDTH_PACKAGE"
```

The script extracts the pinned source, checks the generated code tables and 924 cases across 40 record types, then compares eight independent digests against the native tests. The first argument may be `-` for an uncompressed archive of the pinned `packages/rpc` sources on stdin. Run the Blood suite as well to recompute the native side. The oracle covers routes, policy and replay, state helpers, Unicode limits, file arguments and card projections. The transport and stream checks use deterministic offline fixtures.
