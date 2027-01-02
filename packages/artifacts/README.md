# Workflow artifacts

`smithers.artifacts.ArtifactStore` stores bytes under their SHA-256 address. Use `put` for new bytes, `get` to read and verify a known address, and `has` or `find_missing` to plan transfers. A presence check alone cannot establish that an existing file still matches its address.

## Choose a store

| Layer | Write | Read |
| --- | --- | --- |
| `ArtifactStore.Filesystem(workspace)` | Publish under `.flows/objects/xx/DIGEST` with per-address ownership. | Read at most 16 MiB and verify the digest. |
| `ArtifactStore.Remote(shared)` | Send the bytes over the supplied `ArtifactHttp` service. | Read a bounded response and verify the requested digest. |
| `ArtifactStore.Combined(combined(shared))` | Write to the primary first. Report a dropped upload to `TransferObserver`. | Prefer the primary. On a miss or corruption, verify the shared copy and attempt local repair. |

The filesystem layer needs an existing absolute workspace with readable, nonsymlink directory components. On macOS, use a workspace the calling process may traverse. The [native CLI](../../README.md#store-workflow-artifacts) uses this layer.

To use a shared tier, provide `smithers.keys.Digest.Native` and your own [ArtifactHttp](src/remote.blood) layer. The host owns the endpoint, credentials, connection lifetime and network permissions. Use a monotonic millisecond clock. Enforce each remaining time budget while opening and reading. Disable automatic redirects and never let a caller override the protocol headers. Each successful open has one matching close, including failures and timeouts.

With those services in scope, a Blood caller can do the following.

```blood
let shared = smithers.artifacts.remote(smithers.artifacts.RemoteOptions {
    chunk_bytes: .Some(1048576), policy: .Minimal,
})?
let address = shared.put(b"abc")?
let bytes = shared.get(address)?
```

The [protocol tests](src/remote_protocol_tests.blood) exercise the same operations with a scripted host. Whole-object PUT is the default. Ranged uploads share one deadline across HEAD, resume, chunks and whole-object fallback. A successful final chunk needs length confirmation. Use `put_at(digest, bytes)` to refuse a mismatched address before sending anything. Deadlines default to 60 seconds, downloads to 256 MiB and missing-list replies to 256 KiB. Missing queries validate the full input, preserve first-occurrence order and send at most 1,000 unique addresses per request. Ambiguous JSON replies are rejected.

## Publish and replay

For a combined store, provide a primary `ArtifactStore` and `TransferObserver` in the enclosing scope. The primary must implement the digest contract. A dropped copy leaves the primary result available. Install `TransferObserver.Ignore` only when losing that diagnostic is acceptable. Transfers here run serially within the call.

For a shared workflow outcome, use [ArtifactSync.Shared](../engine-store/src/artifact_sync.blood) over the local primary and the same remote. Call `publish` **before** making the outcome visible. It probes, uploads only missing objects and confirms retention. A rejected probe, failed upload or missing confirmation prevents publication. The local-only layer does no network work.

Call `hydrate` after a missing-artifact error. A true result means retrying the verified read is worthwhile. Always verify every referenced object with `get` before applying output changes.

| Download policy | Hydrate missing objects | Combined read on a miss |
| --- | --- | --- |
| `All` (default) | Fetch, verify and store locally | Write back |
| `Toplevel` | Check shared presence | Write back |
| `Minimal` | Check shared presence | Read through |

All three policies attempt to repair corruption. Use the combined store on replay when hydration checks only presence. The [sync tests](../engine-store/src/artifact_sync_tests.blood) distinguish a lost upload from a failed confirmation.

These services are available to hosts. The bundled workflow runner still stores inline outcomes. It does not spill values automatically, supply an authenticated network client, combine concurrent requests for the same address or collect abandoned objects.

## Reproduce the comparison

The optional TypeScript test reads a Smithers checkout at `ab9230be5` with its dependencies installed. It verifies the source hashes and records 66 trace entries for 14 probe responses. The Blood tests check the same trace digest without a network or TypeScript dependency.

```sh
bun --no-install --no-env-file packages/artifacts/test/remote_reference.ts "$SMITHERS/packages/smithers/flows/artifacts"
blood --frozen test --guard --engine native packages/artifacts packages/engine-store/src/artifact_sync_tests.blood
blood --frozen test --guard --engine native packages/artifacts -k 'remote resume offsets' --seeds 30101:1000
```
