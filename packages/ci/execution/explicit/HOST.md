# Running an approved comparison

Use `ci.execution.explicit.run` for a factory measurement on a trusted private host. It binds the [native comparison engine](README.md) to the current local line and authenticates the proof against the original process receipt and SQLite journal. Importing the package gives a checkout no authority to run a command.

For signed measurements, [install the same attestation and verification policy](../host/SIGNING.md) on the trusted host. The approval defaults to legacy unsigned operation. It never reads a signing key from a comparison request.

## Set up the host

1. Compile the approval into trusted host code. Review the repository, line, full commit OID, tool, absolute executable path and lower-case SHA-256 hashes of the native binary and both raw input files independently. Never compute a grant from the checkout, a request, a plan or a tool response.
2. Hold an exclusive lease on the line and private scratch parent throughout the call. Use `ci.adapters.git.isolate` for the private bare mirror. Keep a separate persistent receipt directory alongside the mirror. Use canonical absolute paths and mode `0700` for these directories. Preserve the journal and receipts through retries. Use a machine where the host trusts the OS, tool installation and other writers. This package provides no OS sandbox.
3. Open the initialized L1 database at `directory/l1.sqlite` for writing and load the actual `ci.chain.core.State`. Use the local issuer policy from `ci.execution.local_init`. Install `ci.execution.explicit.Native` at the entry point along with the system filesystem, process, environment and SQLite providers. The caller retains ownership of the database, mirror and scratch directories.

```blood
let approval = ci.execution.explicit.Approval {
    isolation: .TrustedPrivateHost,
    repo: reviewed_repo, line: reviewed_line, oid: reviewed_oid,
    comparison: ci.execution.explicit.Comparison {
        tool: .Cmp, executable: "/usr/bin/cmp", sha256: tool_sha256,
        expected: ci.execution.explicit.Operand { name: "expected.txt", sha256: expected_sha256 },
        actual: ci.execution.explicit.Operand { name: "actual.txt", sha256: actual_sha256 },
    },
}
let request = ci.execution.explicit.Request {
    oid: requested_oid, cold: true, speculative: true, run: run_number,
}
let measured = ci.execution.explicit.run(db, directory, repo, receipts, state, approval, request)?
```

`Approval.isolation` defaults to `.Disabled`. The default target is `//:coarse_package_json_test`. The host accepts exactly one root comparison with a matching declaration and no dependencies or blockers. It independently inspects the approved Git object, rebuilds the frozen graph and obligations, verifies the subject, plan and unit inputs, then checks the executable and both operands. The engine invokes only `cmp -s` or `diff -q` with the approved names. It never evaluates the declaration as a script.

The call needs `std.sys.Fs`, `std.sys.Process`, `std.sys.Env`, `smithers.sqlite.Native`, `std.Unsafe`, `std.mem.Arena` and `ci.execution.explicit.Host`. It returns `Measurement` or fails with `ci.execution.line.LineError`.

## Interpret the result

- `key` identifies the measurement. `proof` is the entire admitted proof. The host reconstructs it from the recorded batch and immutable receipt and requires exact equality. `complete` is true for a proven match. A genuine difference returns `complete = false` with process exit 1. Execution trouble or missing evidence fails the call.
- `cold` and `proof.fresh` reflect the requested mode. The comparison process always runs with cache reads disabled. The engine never claims a cache hit.
- `speculative = true` permits either mode on a reviewed entry of the active line and epoch. The call leaves the line state, classifier and safe head unchanged. `promoted` is always false. Retry with the same run number, OID, mode and sequence. A settled audit sets `replayed` only after the host checks its original receipt and journal evidence again.
- Ordinary verification requires `Approval.allow_promotion = true`, `speculative = false` and `cold = false`. Only a forward, unverified tip is eligible. It reserves a unique run number on that lineage, authenticates a fresh measurement before settling the request, then calls `verify_once` with no further dispatch allowed. A verified match sets `promoted`. A verified difference retains the previous safe head and opens an incident. Ordinary rechecks of existing anchors, cold promotion and past revisions are refused. Those cases would need separate revocation handling.

## Recovery

Serialize state changes outside this function. The host checks the live state digest, refuses unresolved measurements and cache fences, and never adopts an earlier verifier settlement. A failed call can leave an operation claimed, a verifier scheduled, or a verification already committed before its summary was stored. Reload L1 and reconcile the original operation before taking any further action. An unknown dispatch is never permission to repeat it. The caller owns operation storage, retention and any later repair.

The [integration tests](src/host_tests.blood) use real Git, SQLite, `cmp` and `diff`. The [refusal tests](src/host_refusal_tests.blood) cover stale or changed approvals, frozen state, mismatched stores, re-identified proof rows, detached journal evidence, missing receipts and prior settlements.
