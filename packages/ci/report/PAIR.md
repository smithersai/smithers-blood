# Compare parent and merge results

Use `smithers-ci opencode compare` after testing the **same batches** on two checkouts. A process that failed on both revisions still blocks the merge comparison. Matching failure names tell you where to investigate. They do not prove a common cause.

The [Blood implementation](src/pair_compare.blood) takes a typed pair. The [offline commands](../src/pair_command.blood) only read standard input and write their result. The [direct runner](../src/direct_host.blood) can also collect a fresh pair from two trusted local checkouts. The offline HTML contains its counts and file lists even when JavaScript is disabled.

## Run directly on two checkouts

From the merge checkout, point `--parent` at a separate checkout of its first parent. Both must be clean Git roots with dependencies already installed. Use worktrees you trust in an isolated environment. Put the report directory outside both roots so that redirecting output does not dirty either tree.

```sh
out="$(mktemp -d)"
smithers-ci opencode compare plan --parent ../parent > "$out/schedule.json"
```

The plan runs no test process. It reads the merge with the usual OpenCode selector, validates every batch against both trees, and emits `smithers.opencode.schedule.v1`. Inspect `base`, `commit`, `selected`, `files` and the ordered `batches`. Check the phases, projects, scripts and file arguments before execution. To focus on one package, pass `--targets packages/util` to both commands. Pin the scoring clock with `--at-ms N` for reproducibility. You can also supply `--threshold N` or `--model PATH`. The same model digest check applies.

```sh
compare_exit=0
smithers-ci opencode compare run --parent ../parent > "$out/paired.json" || compare_exit=$?
case "$compare_exit" in
  0|1|3) smithers-ci opencode compare render < "$out/paired.json" > "$out/comparison.html" || test "$?" -eq "$compare_exit" ;;
  *) exit "$compare_exit" ;;
esac
printf 'Comparison exit %s\n' "$compare_exit"
```

Run recomputes the schedule from the checkouts. It never accepts a command from a report. First it executes every parent batch, then every merge batch. On each side, selected files run before the omitted files. Arguments follow the [same grouping and UTF-16 limits](../../flows/README.md#ci-batches) as regular CI. Bun receives the selected files as individual arguments. The original package script stays visible in the receipt even when explicit files replace a `src` selector.

For a large suite, add `--batch-files 64` to both `plan` and `run`. This divides each existing batch into consecutive groups of at most 64 files. It preserves the selected files, their order, the audit coverage and the boundary between phases. Use a positive decimal integer from 1 to 100000. The full schedule must still fit in 1024 batches. Omitting the flag keeps the original schedule.

A new process can change setup cost, shared state and test order. Keep its results separate from the original run. If a process exits before it writes a complete Bun summary, the command exits 2 without a paired receipt. Its diagnostic names the project and reports the exit code, elapsed time and byte counts without echoing test text. Rerun **both** sides of a smaller schedule before comparing.

**Trust boundary.** Only `run` starts Bun. This includes recognized in-tree wrappers, test files, preload code and installed dependencies. [Compiled Blood policy](../src/COMPARE.config.blood) sets a short environment list, colorless output, a 20-minute per-process deadline and a 2 MiB capture limit. Use a disposable home, restrict the filesystem and network, and keep credentials out of both installations. The CLI checks Git state before execution, between revisions and after execution. Ignored files, dependency contents and an unchanged version string do not establish that two hosts are identical.

The runner requires identical supported test scripts and ordinary test files on both sides. It refuses mismatched roots, changed scripts, invalid file names, paths outside the checkouts and a test present on only one revision. Use [the ordinary audit](../../../docs/opencode.md#audit-coverage-across-runs) for newly introduced tests. The [process tests](../../../test/opencode_direct_e2e.py) cover dirty and switched checkouts, no-work preflight failures and real Bun exits.

A complete run writes `smithers.opencode.pair.v1` and uses the comparison exit statuses below. Progress goes to standard error without the test log. An interrupted child or an ambiguous, oversized or incomplete log aborts the run. If using a different execution host, import records as described below.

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

Imported receipts do not authenticate revisions, prove that the two commands were run alike or check the inventory for omissions. [Coverage](../../../docs/opencode.md#audit-coverage-across-runs) tracks the plan across multiple reports. `safeHead` is always null in the comparison.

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

The [importer](src/pair_capture.blood) consumes the final Bun summary, including singular errors and combined snapshot and assertion counts. It checks both the test count and the number of files against the supplied arguments. Every failed test needs a complete timed title or a recognized diagnostic. A missing package is identified by a digest of its name. The existing Prettier label remains readable. Titles timed in seconds and milliseconds produce the same identity. Unsupported summaries, duplicate counters and truncated titles are errors. Bun errors are counted separately from test failures.

In `smithers.opencode.pair.v1` the [observation](src/pair_model.blood) replaces `log` with `passed`, `skipped`, `failed`, `errors`, `assertions`, `snapshots`, `failures` and `diagnostics`. Optional `todo` and `filteredOut` counters are preserved separately. Bun includes todos in the number of tests run and excludes filtered cases. Each failure is the lowercase SHA-256 digest of its full UTF-8 title without the timing suffix. CRLF becomes LF. Repeated titles are preserved. Digests can be matched against known titles. The command, paths, runtime, revisions and any supplied diagnostic labels remain visible.

Both formats require distinct 40-character lowercase revision IDs, phases `selected` or `audit`, and unique repository-relative paths. Use `.` for a root project and prefix each file argument with `./`. Input is limited to 16 MiB, 1,024 batches, 100,000 files and 100,000 failures across both sides. Each log is limited to 2 MiB and 100,000 newline characters.

## Read the comparison

`smithers.opencode.comparison.v1` keeps the original pair. Its `matches` array follows input order even when the page puts failed batches first. Each record compares the multiset of digests and diagnostics within one batch. An equal number of failures can hide a changed test. A failure in one project never cancels one from another project.

- `shared` means matching nonzero exits, error counts and failure identities with at least one identified failure.
- `changed` includes differences between two failures and failures without an identity. `added` and `cleared` distinguish one-sided failures.
- `incomplete` flags a successful process without passes. `passed` means both processes passed.
- Per revision, `falseGreen` is true when the selection passed and the audit failed. It is null when a phase is absent or a successful process had no passes.

In the offline view, press `/` to search projects and paths, and Escape to reset. Open a batch to inspect counters, file arguments, failure digests and diagnostics. In **Run details**, choose **Close** or press Escape to return focus to the details button. **Export view** writes the complete comparison, including filtered rows. The [CLI contract](../../../test/opencode_pair_e2e.py) checks all outcomes, and the [optional browser test](../../../test/opencode_pair_browser.mjs) checks the recorded OpenCode #77775 comparison.
