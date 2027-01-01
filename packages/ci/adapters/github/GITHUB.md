# GitHub branch settlement

`ci.adapters.github` is an optional Blood package with no host capabilities. It builds request values and coordinates host-injected services. It contains no HTTP client, credentials, account configuration, repository discovery, automatic retries or durable writer. The local CLI does not install it.

## Two separate contracts

`fast_forward(destination, expected, next)` implements the low-level Smithers `GitHubProvider.fastForward` contract. It requires a supplied `RefApi`, which is permission to call both provider methods. It performs no proof verification. Use it only inside a host that owns that authority.

| Provider observation | Result |
| --- | --- |
| First read already names the target | `Already` |
| First read differs from the expected base, including a missing branch | `Diverged` |
| One non-force update receives HTTP 200 | `Advanced` with `reconciled: false` |
| Update fails and the next read names the target | `Advanced` with `reconciled: true` |
| Update fails and the previous base remains | `Unknown` with the provider's public detail |
| Update fails and the branch moved elsewhere or disappeared | `Diverged` |

A failed read returns `ProviderError`. The caller cannot infer that a prior write failed from a read error. Provider acknowledgement alone supplies no settlement proof.

`settle(destination)` adds policy and confirmation. It requires both `RefApi` and a trusted `Authority`. Install a host-specific authority and transport at an entry point. The transport layer is optional when the host provides its own `RefApi`.

```blood
provide { HostAuthority, HostTransport, ci.adapters.github.RefApi.Rest } {
    ci.adapters.github.settle(destination)
}
```

The two `Host*` names stand for implementations the application must supply. The [offline tests](src/github_settlement_tests.blood) provide concrete implementations over fixtures.

1. `Authority.snapshot(destination, .Start, .None)` supplies the current exact line, provider destination and [settlement input](../../factory/src/settlement.blood). The host verifies proof identity, epoch, revocations, ancestry, audit, access and reviews independently. Missing authority or a factory hold prevents the write. An existing base is required. This adapter never creates a ref.
2. Read the branch. A changed base stops dispatch. A branch already at the proved target still requires confirmation. Otherwise, refresh the snapshot in `.BeforeUpdate` with the observed base. Check the full destination, identical proof and current policy again immediately before attempting one update.
3. Read again after **every** attempted update, even after a 200. Only a matching target followed by a current, matching `.Confirm` snapshot can return `Confirmed`. Equality follows the factory's policy for an already-current ref. A revoked settled proof can yield `Contested`. A changed proof or unreadable result yields `Unverified`.
4. `Delivery` distinguishes no attempt, an acknowledgement, and a missing or refused acknowledgement. It does not attribute who moved a branch. A host must persist intent and outcomes, reconcile ambiguous attempts with authoritative reads, and obtain a new authorization before any further attempt.

The wire contains `sha` and `force: false` only. **There is no expected-base field in this PATCH.** A read followed by a PATCH cannot implement atomic compare-and-set against concurrent writers. A deployment requiring that guarantee must independently serialize writers or provide a stronger host operation. No local decision makes a remote ref immutable or proves it will remain current.

## REST boundary

`read_request` builds GET on the singular `git/ref/heads/…`. `update_request` builds PATCH on the plural `git/refs/heads/…`. Branch segments and repository components use the reference UTF-8 component encoding. Request values contain just the method, URL, public media types and optional JSON body. The host owns destination allowlisting, authentication, transport, redirect refusal, response limits, read freshness and cancellation. Returning `.None` from `Transport.send` reports an unavailable call. Supply only safe public error details from a custom `RefApi`.

A GET 404 means an absent ref. Other non-200 reads are unavailable. Non-200 updates are refused. Matching the reference, a 200 update body is never a substitute for a read. The decoder additionally rejects duplicate JSON members, invalid Unicode, a mismatched ref, a non-commit object, empty SHAs and read bodies over 256 KiB. The low-level constructor allows HTTP fixture endpoints and short symbolic SHAs. The settlement coordinator requires HTTPS, a valid branch, simple repository components and full, nonzero, same-width lower-case hexadecimal OIDs of 40 or 64 characters. Endpoints and individual identity strings are bounded at 4096 bytes. The host still owns trust in all supplied snapshots.

## Offline checks

From the workspace root, run the following checks. The optional TypeScript comparison takes a local copy of `packages/ci/src/adapters/GitHubProvider.ts` from Smithers `ab9230be5db134584945d7306f01fb7b9ed36cc0` with its Effect dependency installed. The [pinned oracle](../../../../test/github_reference.ts) verifies the file hash before importing it. It supplies an in-memory transport and an empty credential callback. It compares 75 ordered provider histories, 11 read/update status pairs and encoded request shapes against the same digests as the native tests.

```sh
blood check packages/ci/adapters/github/src/*.blood
blood lint packages/ci/adapters/github/src/*.blood
blood test --all-reaching --guard --engine native packages/ci/adapters/github/src/*.blood packages/ci/factory/src/settlement*.blood
bun --no-env-file --no-install test/github_reference.ts /path/to/packages/ci/src/adapters/GitHubProvider.ts
```
