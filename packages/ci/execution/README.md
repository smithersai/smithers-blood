# Derive a committed revision

[derive_commit](src/derive_flow.blood) reads one isolated Git commit and its tree, computes the first-parent patch when available and resolves both requests from the v4 reducer. The result contains the next state, a verdict and an optional classifier decision. The caller must commit them together against the previous state digest.

At a [shallow boundary](runner/src/shallow_tests.blood), the initial observation preserves the original parents and commits a missing diff. The classifier abstains with `missing_diff`. All obligations remain visible. A later revision needs a real delta against the existing cursor. Deepen a disconnected checkout before resuming. The host never substitutes an empty change or a whole-tree patch for missing ancestry.

A [Latin-1 text edit](runner/src/raw_patch_tests.blood) still has a known diff. Attachment uses the [derivation digest](../adapters/README.md#patch-bytes-and-identity) over the exact Git output when the patch contains invalid UTF-8. A failed Git command or invalid path remains an error.

For complete history, the local adapter knows which paths changed. It supplies null for each of the 62 unmeasured host features. A local observation cannot establish a verified head. [The executable example](src/derive_flow_tests.blood) checks this with a Unicode filename, a package script and a duplicate commit.

Run `blood test --guard --engine native --all-reaching packages/ci/execution/src/ packages/ci/execution/runner/src/shallow_tests.blood packages/ci/execution/runner/src/raw_patch_tests.blood` from the workspace root.
