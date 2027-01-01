# Capability sets

A request must match at least one pattern in every group. An empty group denies all requests. A set with no groups has no additional constraints. Request validation and work limits still apply. `CapabilitySet.within(inner, outer)` asks for one complete witness group per outer group. It can refuse a containment that cannot be proved syntactically.

```blood
let source = smithers.capability.CapabilitySet.from_patterns([
    smithers.capability.CapabilityPattern { action: "fs:read", resource: "src/**" },
])?
let request = smithers.capability.Capability { action: "fs:read", resource: "src/index.blood" }
let budget = smithers.capability.SetBudget.init()
assert source.allows_bounded(request, mut budget)
```

Use a single `SetBudget` across all candidate grants for one decision. Matching charges both the original and normalized forms of relative paths and accounts for the additional pass in trailing command wildcards. Costs use UTF-16 units to match the upstream matcher. A request that uses the exact remaining budget can succeed. If a comparison needs more than the remainder, it exhausts the budget and fails closed. Skipping a different action requires no pattern match.

## Check parity

Run `blood test --guard --engine native packages/capability` from the workspace root. [The fixed matrix](src/containment_tests.blood) includes unions, intersections, a Unicode filename, relative paths, filesystem and subprocess patterns. [The generated tests](src/capability_set_tests.blood) also verify that intersection never adds authority.

To compare the matrix with [Smithers ab9230be](https://github.com/smithersai/smithers/tree/ab9230be5db134584945d7306f01fb7b9ed36cc0/packages/smithers/flows/capability) from a checkout with dependencies installed, run `bun packages/capability/test/compare.ts /path/to/smithers/packages/smithers/flows/capability`. This optional development check reads the cases directly from the Blood test.
