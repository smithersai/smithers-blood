# fuzz

Deterministic property-based unit tests for integers and fixed tuples. This package ports the bounded, synchronous part of `@smthrs/fuzz` from Smithers `ab9230be5`. Add `Dep { name: "fuzz" }`. The library has no dependencies or host capabilities.

## Check a law

```blood
namespace law_example;

priv fn additive_identity(n: i64) -> bool { n + 0 == n }

pub fn check() -> smithers.fuzz.Report fails { smithers.fuzz.FuzzError } {
    provide { smithers.fuzz.Property.Scalar(additive_identity) } {
        let options = smithers.fuzz.Options { seed: .Number { value: 1 }, executions: 100 }
        smithers.fuzz.run(smithers.fuzz.integer(-100, 100), options)?
    }
}
```

`.Passed` means the completed samples satisfied the property. `.Falsified` contains confirmed failures, reduced inputs and replay tokens. `.Flaky` records failures that changed on confirmation. `.Exhausted` means every exploratory run was discarded. `.ReplayMismatch` means the saved shrink path cannot be followed. `format_report(report)` returns an optional diagnostic.

## Reproduce a UI inconsistency

The second example deliberately claims that every enabled page is in range. The generated tuple represents the selected page, the page count and an enabled flag. The property records which states it visits. Use `probe.score(label, value)` to retain a new maximum for a numeric measurement.

```blood
namespace page_example;

priv layer Selection: smithers.fuzz.Property {
    fn check(values: Vec<i64>, mut probe: smithers.fuzz.Probe) -> smithers.fuzz.Outcome {
        let enabled = values[2] > 0
        if enabled { probe.observe("enabled") }
        smithers.fuzz.expect(!enabled || values[0] < values[1])
    }
}

pub fn check(replay: Option<str>) -> smithers.fuzz.Report fails { smithers.fuzz.FuzzError } {
    let pages = smithers.fuzz.Bounds { minimum: .Some(0), maximum: .Some(14) }
    let flag = smithers.fuzz.Bounds { minimum: .Some(0), maximum: .Some(1) }
    let domain = smithers.fuzz.Arbitrary.Tuple { members: [pages, pages, flag] }
    let options = smithers.fuzz.Options { executions: 60, seed: .Number { value: 23 }, replay: replay.clone() }
    provide { Selection } { smithers.fuzz.run(domain, options)? }
}
```

Call `page_example.check(.None)` first. Pass a finding's `replay` field to the same function to regenerate its reduced input. Replaying bypasses corpus reads and writes. A changed law may now pass or produce a different signature. The report records the current outcome and shows any signature change.

## Keep regression examples

Use `run_target` with a named `Target` and an explicit `Corpus`. The store is scoped by target ID. `Corpus.Memory` survives across calls inside the same `provide` block. A custom store can implement `load` and `save` with the same `StoredEntry` records. Preserve insertion order and replace an existing entry by its target ID, kind and key.

```blood
namespace regression_example;

priv fn small_page(n: i64) -> bool { n < 7 }

pub fn recheck() -> smithers.fuzz.Report fails { smithers.fuzz.FuzzError } {
    let target = smithers.fuzz.Target { id: "page-count", revision: "v1",
        arbitrary: smithers.fuzz.integer(0, 30), json_codec: true }
    provide { smithers.fuzz.Property.Scalar(small_page), smithers.fuzz.Corpus.Memory } {
        let _ = smithers.fuzz.run_target(target)?
        smithers.fuzz.run_target(target, smithers.fuzz.Options { executions: 0 })?
    }
}
```

Saved failures run before new examples. Setting `executions: 0` checks saved failures only. A stored tape is eligible only on its own revision. With `json_codec: true` the reduced value can survive a revision change if it still fits the current domain. Such a result has no replay token for the new generator. Wrong codecs, corrupt records and store failures stop the run with a `FuzzError`. A generator path that has gone stale increments `stats.stale`.

## Scope and limits

- `.Int {}` uses the integer size ramp. `integer(minimum, maximum)` uses inclusive signed 32-bit bounds. `.Tuple` supports 1–32 integer components with independent bounds. The scalar layer takes a pure predicate. A custom `Property` receives the ordered values and a per-evaluation probe. Return `expect(ok)` or `property_error(tag)` for a law, `.Limited` for a discarded evaluation, or fail with `FuzzError` to stop.
- Defaults are seed 1, 100 executions, size 100, 1,000 shrink inspections and one confirmed signature. Use integer or text seeds. A plateau counts executions without progress. `min_executions` delays plateau termination. The execution cap and confirmed-finding limit remain hard stops. Limits are 100,000 executions, size 32,767, 10,000 shrink inspections and 1,000 distinct confirmed findings.
- The runner follows Effect 4.1.1's integer choice order, numeric bias and shrink contexts. It retains structural features, causes, observation hit buckets and score maxima. A smaller candidate is accepted only when its failure signature agrees. Each reduced failure is rechecked before persistence.
- Compatibility covers `fuzz1:` replay tokens and `effect-fuzz 2` corpus text, with legacy version 1 reads. Inputs are bounded to 4,096 generator words and records or encoded token bodies to 192 KiB. Only empty schedule tapes are accepted. The runner uses explicit execution budgets, with no wall clock, fiber scheduler, automatic spans, defect trapping, arbitrary schema compiler, filesystem or Vitest integration.

## Verify

From the workspace root, use Blood 0.0.30, Bun and a trusted Smithers checkout containing the pinned revision and installed Effect 4.1.1.

```sh
blood lint packages/fuzz/src
blood test --guard --engine native --all-reaching --all-errors packages/fuzz/src
python3 packages/fuzz/test/reference.py "$SMITHERS" "$SMITHERS/node_modules"
```

The comparison builds a separate consumer depending only on `fuzz`, runs all three examples, and compares evaluation order, reports, diagnostics, replay tokens and saved cases against the pinned package. The native tests also use Blood's generated `std.Tape` cases to check interval and replay invariants.
