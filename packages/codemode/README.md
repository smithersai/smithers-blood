# Code Mode for CI reports

The Blood CLI validates a Smithers CI plan and passes a read-only projection to a pluggable interpreter. The default provider uses Anomaly’s `@opencode/codemode` 2.7.0, Effect 4.1.0 and PsychoScript 0.22.0. Bun runs the trusted bridge. Only `CodeMode.make(...).execute(source)` interprets guest code.

## Install the default provider

Use a trusted installation directory separate from the repository being analyzed. From the Smithers Blood checkout, with Bun 1.4.5 or a compatible release already on PATH, run

```sh
runtime="$(mktemp -d)"
cp packages/codemode/provider/{provider.mjs,package.json,bun.lock} "$runtime/"
(cd "$runtime" && bun install --frozen-lockfile --ignore-scripts)
python3 packages/codemode/check-provider.py /absolute/path/to/smithers-ci "$runtime"
python3 packages/codemode/check-boundary.py /absolute/path/to/smithers-ci
```

The boundary test uses a temporary transport that treats the program as data. It checks exact byte limits, invalid Unicode, projection and error exits. The provider smoke test prints `Code Mode passed 6 provider checks`. It uses a temporary two-test report and checks explicit failure when the provider is missing. No dependencies are installed by the CLI. Run the same test with the combined Smithers Blood binary if using that entry point.

## Query a plan

Provide a JSON report produced by `smithers-ci opencode --base REF`. An explicit `--runtime DIR` selects the trusted **installation directory** containing the bridge and its own node_modules. If omitted the CLI uses `codemode/` beside the executable. Never select a directory supplied by the guest or by an untrusted checkout.

```sh
smithers-ci codemode --runtime "$runtime" --report plan.json \
  --code 'return await tools.ci.summary({})'

smithers-ci codemode --runtime "$runtime" --report plan.json \
  --code 'const rows = await tools.ci.selected({offset: 0, limit: 20}); return rows.map(r => r.file)'
```

`summary` returns the commit, base, total test count and selected count. `selected` returns only selected rows with file, project, distance, score and reason. The offset starts at zero and the limit defaults to 50, with a maximum of 100. The guest receives neither the report path nor the skipped rows. It has no filesystem, network, shell or CI mutation tool.

The report must be a regular UTF-8 file up to 16 MiB, with unique test file names and consistent counts. File names are relative paths inside the declared project. Keep Unicode, whitespace and line breaks in names as supplied by Git. Repeated plan or decision keys, unpaired surrogates, NUL in paths and inconsistent decisions are rejected before the provider runs. Only edited tests have distance zero. Edited, mandatory and flagged rows must run. Predicted skips must have `run: false`.

The program limit is 64 KiB. The default runtime allows two seconds of guest execution, 32 tool calls and 64 KiB of retained output. The host sets a ten-second process deadline and rejects result documents larger than 256 KiB. These limits do not impose an OS memory quota.

Success writes the Code Mode JSON result and exits 0. Guest failures write the diagnostic JSON and exit 1. Bad input, a missing dependency, failed transport or invalid response exits 2. Check the installed versions and repeat the locked install in a fresh directory if the provider cannot start. For upgrades, switch the trusted directory only after the smoke test passes. Remove the temporary provider directory when finished. No database migration is involved.

## Supply another provider

Implement the Blood `codemode.Runtime` service in a layer and provide it around `codemode.query(report_json, source)`. Its `execute(request)` receives typed `code` and `report` fields. Return a single JSON document with a boolean `ok`, `toolCalls` array and either `value` or a diagnostic `error` containing `kind`. A successful `value` may be JSON null. Tool calls need a nonempty `name`. Optional `logs` and diagnostic `suggestions` contain strings. Each warning is a diagnostic. `truncated` is a boolean. Send valid UTF-8 and unique keys on the envelope, calls, diagnostics and locations. The CLI preserves the original result bytes, including provider extensions, and adds a final newline. Return a typed transport failure if the provider is unavailable. The CLI never switches providers on error. See the injected layer in `src/runtime_tests.blood` for a provider that requires no host effects.
