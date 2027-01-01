# Compare parent and merge results

Use `smithers-ci opencode compare` after testing the **same batches** on two checkouts. A process that failed on both revisions still blocks the merge comparison. Matching failure names tell you where to investigate. They do not prove a common cause.

The [Blood implementation](src/pair_compare.blood) takes a typed pair. The [CLI](../src/pair_command.blood) only reads standard input and writes its result. It never runs the recorded commands. The offline HTML contains its counts and file lists even when JavaScript is disabled.

## Keep the original commands together

1. Freeze the merge selection and the wider audit. Use the identical runtime, package directory, test command and ordered file arguments on both checkouts. Use the same install, network and filesystem policy. Run serially if the processes share resources such as ports.
2. Preserve the real process exits, elapsed milliseconds and complete **colorless** Bun output in a private capture. Review the metadata before sharing it. A command string, project name or file path can contain private information.
3. Import once. Share the receipts only after review. Keep raw logs private.

```sh
smithers-ci opencode compare capture < private-input.json > paired.json
smithers-ci opencode compare < paired.json > comparison.json
smithers-ci opencode compare render --pr 77775 --title 'Require a declared cache TTL' < paired.json > comparison.html
```

Capture returns 0 after a valid import, including a recorded failure. Both comparison commands use the same statuses and write their output for 0, 1 and 3. A shell with `set -e` will stop at the first nonzero status unless you handle it.

| Exit | Meaning |
| --- | --- |
| 0 | Every supplied merge batch passed and both sides have observations. |
| 1 | At least one merge batch exited nonzero. This takes priority over incomplete batches. |
| 2 | Invalid input or I/O error. Discard the output. |
| 3 | A successful process on either side recorded no passing tests. |

The CLI does not authenticate revisions, prove that the two commands were run alike or check the inventory for omissions. [Coverage](../../../docs/opencode.md#audit-coverage-across-runs) tracks the plan across multiple reports. `safeHead` is always null in the comparison.

## Minimal capture

This synthetic example records a test that failed on both sides. The two timing suffixes differ. Import returns 0 and both comparison commands return 1.

```json
{
  "schema": "smithers.opencode.capture.v1",
  "base": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "commit": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "runtime": "Bun 1.4.5",
  "batches": [{
    "phase": "selected",
    "project": "packages/core",
    "files": ["./example.test.ts"],
    "script": "bun test",
    "parent": {
      "exitCode": 1, "elapsedMs": 18,
      "log": "(fail) cache refresh [1.22ms]\n\n 0 pass\n 1 fail\nRan 1 test across 1 file. [10.00ms]\n"
    },
    "merge": {
      "exitCode": 1, "elapsedMs": 21,
      "log": "(fail) cache refresh [2.22ms]\n\n 0 pass\n 1 fail\nRan 1 test across 1 file. [15.00ms]\n"
    }
  }]
}
```

The [importer](src/pair_capture.blood) consumes the final Bun summary, including singular errors and combined snapshot and assertion counts. It checks both the test count and the number of files against the supplied arguments. Every failed test needs a complete timed title or a recognized diagnostic. The current load diagnostic identifies a missing Prettier dependency. Unsupported summaries, duplicate counters and truncated titles are errors. Bun errors are counted separately from test failures.

In `smithers.opencode.pair.v1` the [observation](src/pair_model.blood) replaces `log` with `passed`, `skipped`, `failed`, `errors`, `assertions`, `snapshots`, `failures` and `diagnostics`. Each failure is the lowercase SHA-256 digest of its full UTF-8 title without the timing suffix. CRLF becomes LF. Repeated titles are preserved. Digests can be matched against known titles. The command, paths, runtime, revisions and any supplied diagnostic labels remain visible.

Both formats require distinct 40-character lowercase revision IDs, phases `selected` or `audit`, and unique repository-relative paths. Use `.` for a root project and prefix each file argument with `./`. Input is limited to 16 MiB, 1,024 batches, 100,000 files and 100,000 failures across both sides. Each log is limited to 2 MiB and 100,000 newline characters.

## Read the comparison

`smithers.opencode.comparison.v1` keeps the original pair. Its `matches` array follows input order even when the page puts failed batches first. Each record compares the multiset of digests and diagnostics within one batch. An equal number of failures can hide a changed test. A failure in one project never cancels one from another project.

- `shared` means matching nonzero exits, error counts and failure identities with at least one identified failure.
- `changed` includes differences between two failures and failures without an identity. `added` and `cleared` distinguish one-sided failures.
- `incomplete` flags a successful process without passes. `passed` means both processes passed.
- Per revision, `falseGreen` is true when the selection passed and the audit failed. It is null when a phase is absent or a successful process had no passes.

In the offline view, press `/` to search projects and paths, and Escape to reset. Open a batch to inspect counters, file arguments, failure digests and diagnostics. **Export view** writes the complete comparison, including filtered rows. The [CLI contract](../../../test/opencode_pair_e2e.py) checks all outcomes, and the [optional browser test](../../../test/opencode_pair_browser.mjs) checks the recorded OpenCode #77775 comparison.
