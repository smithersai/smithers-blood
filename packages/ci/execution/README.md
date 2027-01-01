# Derive a committed revision

[derive_commit](src/derive_flow.blood) reads one isolated Git commit and its tree, computes the first-parent patch and resolves both requests from the v4 reducer. The result contains the next state, a verdict and an optional classifier decision. The caller must commit them together against the previous state digest.

The initial local adapter knows which paths changed. It supplies null for each of the 62 unmeasured host features. A local observation cannot establish a verified head. [The executable example](src/derive_flow_tests.blood) checks this with a Unicode filename, a package script and a duplicate commit.

Run `blood test --guard --engine native --all-reaching packages/ci/execution/src/` from the workspace root.
