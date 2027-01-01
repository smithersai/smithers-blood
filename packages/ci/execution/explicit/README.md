# Explicit native comparison engine

`ci.execution.explicit.Installed` implements the [checkout runner's Engine](../runner/README.md) for a single approved comparison on a trusted, isolated macOS or Linux host. Importing this package enables no command. A permit defaults to `.Disabled`. The host must explicitly choose `.TrustedPrivateHost` and install the layer at an entry point.

## One target

For a small, user-owned test project, commit two regular files named `expected.txt` and `actual.txt` and a root `package.json` with this content.

```json
{"scripts":{"test":"/usr/bin/cmp -s expected.txt actual.txt"}}
```

The existing observer records that text as data. The engine requires exactly one root `coarse` unit, no dependencies, no unresolved obligations and an exact match to the command generated from the permit. It never calls a shell, npm or a repository script. The second supported comparison is `/usr/bin/diff -q expected.txt actual.txt` with `.Diff`. Each tool has one fixed flag. Neither tool can take arbitrary options, directories, standard input or shell syntax.

Review the accepted line and exact measurement before producing the permit **in trusted host code**. Do not generate approval from an untrusted job, manifest, HTTP body or tool response. The host must authenticate the native binary and the expected raw input hashes independently. The fixture tests calculate the installed binary hash locally for portability and own the original file literals.

For one idle line with an approved tip, `ci.chain.heads.schedule(state)?` previews the request the verifier will claim. For an already pending operation use its actual authorized request. Match the requested OID to the correct frozen spine entry. The example assumes an approved ordinary verification, an already initialized journal, a private mirror and the usual SQLite, filesystem, process and system environment providers. The `*_sha256` values are trusted lower-case SHA-256 digests.

```blood
let permit = ci.execution.explicit.Permit {
    isolation: .TrustedPrivateHost,
    key: request.key.clone(), oid: entry.oid.clone(), tree: entry.tree.clone(),
    graph: entry.subject.graph.clone(), inputs: entry.units[0].inputs.clone(),
    partition: ci.chain.cache_triage.trust_scope_of(state)?,
    platform: ci.execution.platform()?, target: "//:coarse_package_json_test",
    cache: true,
    comparison: ci.execution.explicit.Comparison {
        tool: .Cmp, executable: "/usr/bin/cmp", sha256: cmp_sha256.clone(),
        expected: ci.execution.explicit.Operand { name: "expected.txt", sha256: expected_sha256.clone() },
        actual: ci.execution.explicit.Operand { name: "actual.txt", sha256: actual_sha256.clone() },
    },
}
let options = ci.execution.runner.Options { issuer: ci.execution.issuer, platform: permit.platform.clone() }
provide {
    ci.execution.explicit.Installed(repo.clone(), receipts.clone(), move permit),
    ci.execution.runner.LookupSink.Journal(journal.clone()),
    ci.execution.runner.BuildRunner(repo.clone(), move options),
} {
    ci.execution.verify.verify_once(db, journal, state.lineage)?
}
```

The permit's `cache` field must equal `!fresh` for that exact request. All comparisons run cold, including when cache use is allowed. There are zero cache reads, lookups and publications. The journal sink still records the entire measurement before delivery. A different attempt needs a separately authorized key and permit.

Version 2 receipts reconstruct one [recorded target attempt](src/engine.blood) with the command's exit and elapsed milliseconds. Version 1 replay uses the original batch bytes without a history field. Reopening a historical journal verifies the matching receipt, batch, measurement step and proof. Other versions are refused. [The compatibility test](src/legacy_receipt_tests.blood) reopens a synthetic SQLite journal and also rejects a substituted version.

For a cache-disabled dispatch the engine requires the runner's [cold scope](../runner/README.md#cold-execution). The immutable workspace contains only the pinned base environment. The engine applies the seven temporary cache paths to the subprocess after checking the workspace and before claiming the operation. Neither the temporary path nor its ownership metadata changes the action key.

## Check without promotion

Use [the audit API](../runner/README.md#audit-one-revision) for a speculative run. Make the permit for the exact `audit_request` key and set `cache` to `!call.cold`. Install only `Installed` around the call to `ci.execution.runner.audit`. A check can be complete while the safe head is still absent. The [native audit test](src/audit_tests.blood) compares equal and unequal files, verifies the exit code recorded in each receipt and repeats each operation from SQLite. The test also passes the recorded proof to the [local view](../../local/README.md#show-actual-attempts) and checks that a modified attempt cannot reuse the proof ID. No test changes public refs or runs a repository script.

## Host requirements and limits

* The host owns isolation. Supply an exclusive, private scratch parent and a separate `0700` receipts directory beside the isolated bare mirror. Keep the tool installation outside that parent. Keep executables, directories and the checkout exclusively controlled throughout the call. File checks cannot prevent an adversary swapping files during execution. This layer supplies no OS sandbox, privilege separation, key distribution or network isolation.
* Use trusted, canonical absolute paths with a pinned native `cmp` or `diff` installation up to 16 MiB. No symlink, writable-by-others or set-ID tool is accepted. Both operands must be distinct root-level tracked regular files of at most 1 MiB each. Names and executable path components must begin with an ASCII letter or digit and contain only ASCII letters, digits, dots, underscores and hyphens.
* The engine rechecks the detached OID, tree, platform, observed unit inputs and both working files against the raw Git blobs and approved hashes. It checks the read-only workspace before and after launch. The process gets only `LANG=C`, `LC_ALL=C` and `HOME=/dev/null`, a 10-second timeout and 64 KiB bounded capture. Exit 0 means equal and exit 1 means different. A conflicting byte comparison, diagnostics on stderr, timeout, truncation, signal, spawn failure or other exit yields no evidence.
* The private store keeps a canonical `workspace-<request>.json`, an exclusive `claimed-<hash of key>` file and a content-addressed `receipt-<digest>.json` with exit, elapsed milliseconds and stream hashes. The receipt identifies the workspace, action and session. It retains no raw tool output. Preserve these records alongside the journal. The engine never adopts an existing workspace, overwrites a claim or replays an interrupted dispatch. Reconcile an unknown claim with its original records before resuming. Storage cleanup and retention belong to the host.
* The engine handles no arbitrary test program, repository code, multi-unit build, cache backend or counterfactual checkout. Adding another tool requires a reviewed argument builder, input and exit semantics, and native regression tests. Running a project's own tests would also require a separate execution and isolation policy.

Run `blood test --guard --engine native packages/ci/execution/explicit/src/*tests.blood` from the workspace root. Each [verification test](src/engine_tests.blood) runs one installed tool through promotion on equality followed by a real difference. It checks that the previous verified head survives. The four [audit tests](src/audit_tests.blood) cover equality and mismatch separately for each tool. All six cases use the native host, independently supplied command literals and isolated Git and SQLite fixtures. Each has its own timeout. [Refusal tests](src/refusal_tests.blood) exercise missing tools, stale or changed inputs, altered discovery, duplicate dispatch and process failures.
