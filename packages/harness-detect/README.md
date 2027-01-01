# Harness detection and selection

`harness-detect` ports the offline discovery and selection contract of
`@smthrs/harness-detect` at Smithers `ab9230be5db134584945d7306f01fb7b9ed36cc0`.
It uses Blood 0.0.30, namespace `smithers.harness_detect`, and the existing
`smithers.harness.HarnessHost` service and RPC rows. Neither package needs
capabilities for the example below. Detection never installs, launches,
signs in, retries a blocked candidate, or chooses a model.

## Try a bound workflow

In this workspace add `Dep { name: "harness" }` and
`Dep { name: "harness-detect" }` to your package's `deps`. Save this test
under its `src/` directory and run `blood test --guard --engine native src`
from that package. The expected result is a selected, unverified subscription
and one environment variable name to withhold. No files need to exist.

```blood
namespace example;

test "an explicit request over an inert installation" {
    let fixture = smithers.harness.HarnessFixture {
        home: "/virtual",
        files: ["/virtual/.local/bin/claude", "/virtual/.claude/.credentials.json"],
    }
    let config = fixture.config()
    let request = smithers.harness_detect.HarnessSelectionRequest {
        trigger: .Some(.Workflow), bound: .Some(.Claude), personal: true,
    }
    provide { smithers.harness.HarnessHost.Fixture(move fixture) } {
        let answer = smithers.harness_detect.select_harness_with(config, request)
        assert answer is .Selected { harness: .Claude, credential: .Subscription,
            verified: false, withhold_env, readiness } &&
            withhold_env.len() == 1 && withhold_env[0] == "ANTHROPIC_API_KEY" &&
            readiness[0].unknowns.len() == 5
    }
}
```

If this returns `.NeedsInput`, inspect the ordered `readiness` codes.
For example, removing the binary gives `not-installed`. Omitting
`personal` blocks subscription use. An empty request without a trigger
returns `.NotRequested` without consulting the host.

## Contracts

* `harness_ids()`, `subscription_harness_ids()` and `detectors()` expose the
  declared IDs and launch metadata in RPC order. `harness_models(id)`
  includes suggestions and optional list argv and variable names.
  `harness_model_spec(id)` gives just the binary and model flag.
  Unsupported model flags return `.None`. Static suggestions reproduce the
  pinned reference and make no claim about current availability.
* `detect_harnesses_with(config, only)` returns existing
  `Vec<smithers.harness.HarnessRow>` values. Omit `only` to detect all 12,
  or pass `.Some([.Opencode, .OpencodeKimi])`. An empty filter performs
  no reads. Duplicate IDs cannot add probes. Only installed, requested
  binaries enter the version batch, in catalog order, one slot per binary.
  Return one optional output per slot, including `.None` for a failed probe.
  An unavailable binary never triggers account reads.
* `select_harness(request, rows, evidence)` is pure.
  `select_harness_with(config, request, evidence)` requests exactly the
  bound ID or candidate set, then applies the same policy. Use
  `HarnessSelectionRequest.parse(raw)?` for external request JSON. This
  rejects unknown IDs and explicit null bindings before they can be mistaken
  for an unbound request. Generic `std.json.decode` maps optional nulls to
  absent values and is intended here for trusted typed round trips.
* Evidence is an optional `Map<str, smithers.harness_detect.HarnessEvidence>`
  keyed by RPC ID. Populate it from adapter observations or call
  `evidence_table(value)` with a JSON object. An unrecognized field value
  remains unknown without erasing other observations. A ready subscription
  outranks an unverified subscription, followed by ready and unverified
  metered access. Ties preserve request order. A binding never falls back.
  Only Claude Code and Codex sign-ins can qualify as subscriptions.
  A metered billing observation overrides this inference. The corresponding
  `personal` or `allow_metered` permission must be explicit.
* A selected result carries codes, IDs, and variable names. A local signal
  alone cannot verify access. A host must independently check its authority,
  current access and billing policy before acting. Detection rows may carry
  private display labels and paths. Keep them out of logs. The display-only
  sanitizer and version parser strip controls and bound fields at code point
  boundaries using the reference's UTF-16 limits (256 for account fields,
  64 for versions). `sanitize_display_text` itself leaves length unbounded.

## Host boundary and compatibility

`smithers.harness.HostConfig.portable(home, platform)` enables lexical path
normalization for any injected host. `fixture.config()` uses this same
constructor. Only qualified absolute homes and PATH entries contribute to
lookup. For Windows use `"win32"`, a drive or complete UNC share, and
semicolon-separated PATH entries. POSIX uses colons. `harness_candidate_dirs`
excludes PATH. `find_binary(name, config)` searches explicit candidates first,
including NVM versions sorted by all three decimal components. The ordinary
`HostConfig { home, platform }` and `system_config()` preserve existing
lookup paths because lexical folding can change symlink behavior. The
original `detect_harnesses(config)` and model APIs remain available.

`probe_env(source, platform)` filters supplied `Vec<smithers.harness.NameValue>`
values. Omit the platform to infer Windows from `OS=Windows_NT`. Supply
unique keys. The version environment includes only approved names and
`NO_COLOR=1`. Relative PATH entries are removed. `model_probe_env(id, source)`
adds only that listing's declared names. Its output can contain sensitive
values. Keep it private. This package never runs a listing. A host providing
version probes owns isolation and the 3000 ms timeout.

The shared Blood host represents absent or unreadable data as `.None` or
`false`. It cannot distinguish a thrown host callback from absence. File
read limits and JSON parsing remain those of `harness`. The TypeScript
standalone token-decoding helper and direct account readers are deliberately
outside this API. Blood also refuses NUL-bearing paths and environment
values, invalid leaf extensions, and drive-relative Windows file names.
No account label authenticates anyone.

## Offline checks

Run from the workspace root. The public example test compiles in a temporary
consumer with zero capabilities. The independent differential check needs a
local Git copy of the pinned Smithers source and Bun. It links the original
TypeScript functions with generated inert hosts, then sends only synthetic
inputs to a separate Blood consumer with standard I/O. It compares the
entire catalog and checks every output field, with no live provider calls.

```sh
blood check --all-errors packages/harness packages/harness-detect
blood lint packages/harness packages/harness-detect
blood test --guard --engine native --all-reaching packages/harness packages/harness-detect
blood test --asan --engine native --all-reaching packages/harness packages/harness-detect
python3 packages/harness-detect/test/consumer.py

# Set SMITHERS_SOURCE to an existing checkout containing the pinned commit.
set -eo pipefail
tmpdir="$(mktemp -d)"
trap 'rm -f "$tmpdir/reference.ts"; rmdir "$tmpdir"' EXIT
python3 packages/harness-detect/test/reference.py "$SMITHERS_SOURCE" > "$tmpdir/reference.ts"
bun --no-install --no-env-file "$tmpdir/reference.ts" |
  python3 packages/harness-detect/test/consumer.py --oracle
```

The cases cover 384 selection scenarios, 128 multi-platform host snapshots
and 160 display inputs. Temporary consumer workspaces are removed on exit.
No persistent state or account migrations are needed.
