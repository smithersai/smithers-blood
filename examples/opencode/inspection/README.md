# Inspect a committed workflow inventory

This standalone Blood example reads a trusted local Git checkout. It inspects the committed HEAD for a named platform without checking out files, running repository commands or contacting a provider. From the workspace root, build the binary and reserve a private directory outside the checkout.

```sh
mkdir -p dist
blood build --dev opencode_inspection.main -o dist/opencode-inspection
(
  scratch="$(mktemp -d)" || exit 1
  trap 'rmdir "$scratch"' EXIT
  dist/opencode-inspection /absolute/path/to/opencode "$scratch" darwin-arm64 > dist/inventory.json
)
```

Supply a private scratch directory with mode 0700 and room for a bare Git copy. The adapter requires local Git objects and refuses to reuse an existing `inspection.git`. It removes its own clone on success or failure. Platforms are `darwin`, `linux` and `win32` with an `-arm64` or `-x64` suffix.

Standard output contains one JSON document. `commit` pins the inspected HEAD and `inspectionDigest` covers the complete canonical inspection. Each row in `current` carries an obligation ID, origin labels, typed matrix digest, applicability, optional exclusion proof and optional blocker. Join required rows to the factory check pages by obligation ID. Rows with a witnessed `no` stay in the inventory so the report can explain exclusions.

The public record omits commands, environment values and file contents. Secret-bearing blockers become `secret`. Expressions, oversized or control-bearing labels and free-form diagnostics are redacted. Treat repository names and ordinary workflow labels as public metadata. This example supplies no measurement or verification proof.

Run the native tests and the local CLI fixture from the workspace root.

```sh
blood test --guard --engine native examples/opencode/inspection/src/
python3 -B examples/opencode/inspection/test_cli.py dist/opencode-inspection
```
