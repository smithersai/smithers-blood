# CI plugin composition

Use `ci.execution.plugin` to select a toolset for a frozen inventory.
A decision names plugin versions and scopes. It cannot grant a capability,
install a package or run a command. The original commands remain the baseline.

## Local composition

```blood
namespace ci.execution.plugin;

test "compose a local inventory and replay the decision" {
    let inventory = ci.adapters.languages.Inventory {
        files: ["core/Cargo.toml"],
        commands: [ci.adapters.languages.Command { id: "test", cwd: "core", run: "cargo test" }],
        notes: [],
    }
    let input = Input { inventory: move inventory, previous_toolset: std.text.repeat("0", 64) }
    provide { Toolbelt.Local, StepStore.Memory(4) } {
        let first = execute(input)?
        assert first.fallback.is_none()
        assert first.admitted[0].plugin_id == "rust-cargo"
        assert execute(input)? == first
    }
}
```

For an existing tree, `ci.adapters.observation.inventory_of(tree)` supplies
the same inventory type. The language adapter owns [the ordered registry and brief](../adapters/src/languages_inventory.blood).
Each manifest's pin is the canonical digest of `["plugin", manifest]`.
The brief keeps manifest paths in input order, command IDs and safe working
directories. It hashes command bodies, unsafe working directories and notes.
Note lengths count UTF-16 units. Use trusted opaque command IDs. They pass
through verbatim.

`Toolbelt.Local` uses the deterministic manifest proposer. Its shadow
computes coverage from language roots and command directories. It checks
neither source semantics nor actual test results. No external service,
filesystem access, plugin import or agent process is involved.

## Hosting a toolbelt

Implement the three methods of `Toolbelt` in a trusted layer.

- `propose(brief)` returns the raw JSON proposal. Only this redacted brief
  belongs in a model request. An outage reason is returned in the decision's
  facts, so keep it safe for an audit log.
- `installed(id, version)` returns the local integrity pin or `.None`.
  Look up already trusted implementations. A well-formed proposal can
  contain an unknown ID. Never use these strings to fetch or load code.
- `shadow(candidate, inventory)` receives the full inventory only after
  integrity and requested capabilities and fact kinds pass. Return the
  original command IDs covered and the fact names observed. An empty fact
  list, an undeclared fact or missing in-scope coverage fails the check.

`compose(inventory, previous_toolset)` asks once, then considers candidates
in proposal order. The first refusal selects the fallback reason. All
refusals keep their order. Any refusal, missing command or empty selection
replaces the entire toolset with `coarse` version `1.0.0` at scope `.`.
The decision retains sorted unique facts from successful shadows. Only the
chosen admissions, ordered by plugin ID and scope, enter the toolset digest.

`propose_tools(key, demand, inventory, issuer)` handles a
`ci.chain.core.Demand.ProposeTools` and returns a `ci.chain.core.Answer`.
Supply the inventory that belongs to the demand. The demand provides the
answer subject and the previous toolset, just as in the upstream adapter.

## Trust and replay

The decoder limits proposals to 128 KiB, 16 candidates and eight entries
per fact, capability or reason list. It rejects extra or duplicate fields,
explicit null capabilities, malformed digests and dot-segment traversal.
These bounds apply before any installation lookup. Scopes are matching
labels. Never pass them to a filesystem or shell.

Two upstream details matter for host implementations. The inventory digest
must match the brief. The proposal's previous toolset must be a valid digest,
but equality with the brief is not checked. Each accepted shadow contributes
all the command IDs it reports, including any beyond its own scope. Only
a trusted host can attest that coverage. A decision alone proves no execution.

`execute(input)` uses the derived execution ID for `ci/l1/plugins` and the
single nondeterministic action `ci/l1/PluginStep`. It reuses the first recorded
decision, including fallback results. `StepStore.Memory(capacity)` is bounded
and lives for one layer. For durability, supply a trusted `StepStore` whose
`lookup` reads the record by ID and whose `commit` atomically returns the
first committed result. Serialize concurrent attempts per ID at the host
if even duplicate proposals must be prevented. The adapter checks the ID,
record digest, brief and toolset before returning a replayed result.
Store errors propagate. There is no built-in disk backend or job scheduler.
Canonical encoding uses the existing CI chain limits.

## Verification

Run `blood test --guard --engine native --all-reaching packages/ci/execution/src/`.
The reference fixtures compare canonical digests of 240 combinations of
scope, expected facts and command coverage, then all 128 subsets of the
seven language families through the local proposer. Other checks pin the
registry, brief, toolset, answer and derived execution ID, plus fallback
ordering and replay without another proposal.
