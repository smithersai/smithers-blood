# Replay failure diagnostics

`ci.replay.failures` turns a failed step's captured streams into a short reason and projects failures from recorded target results. The functions are pure. Command text, arguments, URLs, signals and file names are data. Parsing a transcript never starts a process, reads a workspace or consults the environment.

The implementation follows Smithers `packages/ci/src/replay/Failures.ts` and `packages/ci/src/inventory/Secrets.vibe` at `849c604f750f9d56f5b8d862c634114224b22582`, including the child-status and Nix cases in `47f293fbf2`. The Blood API uses snake_case and `std.Json` uses the original wire names.

## Read one failure

Supply the two captured streams from the same failed step. Keep the streams separate so a heading on one cannot be completed by an unrelated message on the other.

```sh
printf '%s\n' '{"stderr":"error: missing input\nmake: *** [build] Error 1","stdout":"","exitCode":2}' |
  smithers-ci replay reason
# {"error":"error: missing input","exitCode":2}

printf '%s\n' 'command failed (exit -1): /bin/sh -c test' 'the tool was terminated by SIGUSR1' |
  smithers-ci replay reason --printed --linux
# {"error":"it printed nothing","command":"test","exitCode":138}
```

The default form requires exactly `stderr` and `stdout` strings plus an optional integer `exitCode` in the safe JavaScript range. An omitted exit stays absent. Duplicate keys, explicit null, unknown fields, malformed UTF-8 and inputs above 1 MiB exit 2 with no JSON result.

Use `--printed` when the only record is the build tool's error text. The optional `--linux` or `--darwin` selects the platform that produced the text. The default is the local platform. An ambiguous printed object can produce `unreadable execution failure` with no command or exit. Exit 0 means the reader produced one diagnostic. The original step can still have failed. The reader never executes the supplied text.

Review the result before sharing it. Even with masking, paths, labels and unrecognized values can identify private data. The [installed CLI tests](../../test/replay_reason_e2e.py) use synthetic inputs.

## Example

The offline comparison compiles and calls this function from a separate native package.

```blood
namespace consumer;

pub fn replay_example() -> bool {
    let output = ci.replay.failures.StepOutput {
        stderr: "error: missing input\nmake: *** [build] Error 1\n",
        stdout: "Tests  1 failed (1)\n",
        exit_code: .Some(2),
    }
    let reason = ci.replay.failures.reason_of(output)
    let row = ci.replay.failures.TargetResult {
        label: "//:compile", status: .Failed, key: "sample", duration_ms: 35.0,
        error: .Some(reason.clone()), exit_code: output.exit_code,
    }
    let marks = Map.new<str, str>()
    ci.replay.failures.remember(mut marks, [row.clone()])
    let failures = ci.replay.failures.failures_of([row.clone()])
    reason == "error: missing input" && ci.replay.failures.failed_as_before(marks, row) &&
        failures.len() == 1 && ci.replay.failures.sentence_of(failures[0]) ==
            "//:compile failed with exit code 2: error: missing input"
}
```

## Host integration

- Supply `StepOutput` to `reason_of` with the two streams kept separate. Exit 127 gets missing-program handling only when stderr names a program. A Nix cause must come from the same stream as its heading. Replay refusals take precedence. Child status lines yield to a more useful error. The final fallback is the last useful line, then `it printed nothing`.
- Use `error_line` for an error-only selection that can return an empty string. Use `diagnostic_tail` for multiline display and `command_line` for a single display field. `first_line` assumes already redacted input. `readable` removes color codes and masks recognizable values. It preserves text for parsing and can still contain controls.
- Use `printed_failure` when all the host has is the build tool's printed error. This handles a first-line `smithers-build/ExecError` JSON object or a plain `command failed (exit N): ...` record, including a quoted multiline script and generated runner call. Unknown plain text has no inferred exit code. Only an observed negative status with a separate tool termination line gets a synthesized signal exit. The default signal table follows the native macOS or Linux target. Pass `.Darwin` or `.Linux` explicitly when reading foreign output. Unknown signals map to 128. Windows and WebAssembly have only the common entries.
- Keep a separate `Map<str, str>` for each replay mode. Call `failed_as_before` before `remember`. A mark combines the exit and first scrubbed error line for one exact label. Skipped and cancelled rows retain history. A pass or cache hit clears it. This display identity has no authority to certify an execution or reuse a cache entry.
- `no_progress` takes minutes. `stopped_results` takes a threshold in milliseconds. An absent record yields one failure per requested label. A present empty record stays empty. An existing failure is reclassified only at or above the threshold with no exit, -1 or 137. Its original exit is then omitted. Rows retain their other modeled fields, including potentially private metadata. Keep those rows internal.
- `failures_of` and `not_reused_of` accept an optional map from label to `StepName`. `sentence_of`, `no_job_passed` and `nothing_passed` render the projected explanation. Any `hit` or `ran` across the supplied baselines counts as a passing step. With no passes, the newest baseline supplies the first failure.

## Bounds and privacy

The host owns collection limits, record validation and the choice of what may be shown. `printed_limit_of` returns the upstream collection budget of 256,000 per requested target, clamped between 8,000,000 and 64,000,000. The parser cannot undo an oversized allocation already made by its caller.

- The reason parser keeps up to 64,000 UTF-16 units per stream. At an exact-length cut it also discards the first partial line. A zero tail limit returns empty. Commands use a 4,000-unit sample plus 200 units of lookahead for masking. Single-line output is capped at 200 units. Cuts preserve whole Unicode scalars.
- `scrub`, `has_secret_value`, `is_secret_name` and `is_literal_secret` implement the inventory's string rules. `scrub_json` applies the shape rules to string values and object keys. It rejects collisions after masking, malformed key/value arrays, depth over 64 and more than 100,000 values. A sensitive key alone does not cause its associated value to be masked. Use a typed allowlist before rendering private data.
- Compared with the source, display fields and commit labels are checked even when supplied directly. Single-line output replaces Unicode line separators and controls. Clipped tails consult up to 4,000 preceding UTF-8 bytes rounded to a scalar boundary for multiline masking and withhold a key fragment through a visible closing marker. A long value with neither a recognizable opening in that context nor a closing marker can escape detection. Shape masking is best effort. Do not feed it real secrets or rely on it as a disclosure policy.
- Object-shaped first lines go through `ci.chain.decode_wire` with an 8 MiB limit, a depth bound and duplicate-member rejection. Ambiguous or malformed object envelopes and incomplete tagged errors return `unreadable execution failure` without serialized fields. Fractional or unsafe integer exits are omitted.
- The types project the fields required here. `RunRecord` holds the commit and results, while some unrelated target metadata remains opaque JSON. This API does not validate a complete run record, implement timing policy, run a replay or modify stored results.

## Reproduce the checks

From the repository root with Blood 0.0.30 and the workspace dependencies available, run the focused checks.

```sh
blood check --all-errors packages/ci/src/replay
blood lint packages/ci/src/replay
blood test --guard --engine native packages/ci/src/replay/*tests.blood
blood test --asan --engine native packages/ci/src/replay/*tests.blood
```

For a differential run, place only the unmodified pinned `Failures.ts` and `Secrets.vibe` in an isolated directory. Supply that directory and an installed Effect 4.1.1 package directory. The script requires Bun, Python 3 and Blood on PATH.

```sh
python3 packages/ci/test/replay/reference.py /path/to/pinned /path/to/node_modules/effect
```

The script checks the two source digests, removes type-only imports and supplies the pinned runner entry string in place of the inventory module. Bun runs with installation and env-file loading disabled. The comparison reads synthetic vectors only. It builds a capability-free copy of the diagnostic library and a Stdio-only caller, then checks decoded outputs against the original functions. Mismatches report field names and indices without dumping input bodies.
