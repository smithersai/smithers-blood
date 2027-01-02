# Catch an OpenCode regression with Smithers

[OpenCode #77922](https://github.com/anomalyco/opencode/pull/77922) changed the Blood encoder for Alibaba video requests. Passing the current tests tells us the merge works on those examples. Running one independent comparison on both revisions also tells us whether it catches the old behavior.

The [31 inputs](src/CASES.config.blood) include a request for a first frame with an extra prompt field. The TypeScript encoder keeps the frame when it merges the prompt. The old Blood encoder replaces the entire input record and loses the frame. Four other overrides lose fields. Four unsupported requests return bodies instead of errors.

| Native implementation | Matches | Differences | Grade |
| --- | ---: | ---: | --- |
| [First parent](https://github.com/anomalyco/opencode/tree/36d27782012a437743087f1b07b4b54719802967/packages/ai-blood) | 22 | 9 | Failed |
| [Merge](https://github.com/anomalyco/opencode/tree/773da6773e0afe1ce06f5c46f338efd1a74a910d/packages/ai-blood) | 31 | 0 | Passed |

The reference is the same [TypeScript source tree](https://github.com/anomalyco/opencode/tree/773da6773e0afe1ce06f5c46f338efd1a74a910d/packages/ai/src) in both revisions. This experiment covers submission bodies and the unsupported-input category. It says nothing about credentials, HTTP behavior, result decoding, service availability or a repository-wide safe head. It sends no requests.

## Replay the recorded results

Run from the Bloody Smithers root with Blood 0.0.30 and Python 3.10 or newer.

```sh
blood pkg fetch
mkdir -p dist
blood build opencode.parity.main -o dist/opencode-parity
python3 -B examples/opencode/parity/test/check.py dist/opencode-parity --report requests.html
```

The [offline check](test/check.py) verifies the saved [TypeScript answers](test/reference.json) and [parent answers](test/parent.json), changes each answer separately, and checks refusal of ambiguous and incomplete records. The saved merge answers are identical to the reference, so the test reuses the same file. This command succeeds only when both the expected failure and the expected pass reproduce.

## Inspect the changes

Open `requests.html` offline. Each column in the chart is one request. Use the arrow keys on the chart or select a case in the list. **Fields** shows what changed, **Input** shows the shared request and **Bodies** shows both native answers. The merge matched TypeScript on every field. An unsupported result means the encoder refused the input before sending a request.

Open **Run details** to inspect the run. Select **Close** with the pointer or press Enter on it to return focus to the details button. Escape also closes the dialog.

Choose **Export data** to save the three recorded answer sets. The renderer rechecks the case matrix, reference, parent and merge before displaying commit names. Reordered JSON object keys leave the output unchanged. These commands reproduce the page and exercise the optional [browser checks](test/browser.mjs) with local Node, Playwright and an installed Chromium browser.

```sh
dist/opencode-parity render < opencode-77922-requests.json > restored.html
cmp requests.html restored.html
node examples/opencode/parity/test/browser.mjs dist/opencode-parity restored.html
```

## Run the actual encoders

Use two trusted, unmodified OpenCode trees. Set `BASE` to the first parent and `MERGE` to the merge above. The latter must have its original `packages/ai` dependencies installed. Run in a private environment without provider credentials. The test uses Bun 1.4.5 with package installation and dotenv loading disabled.

```sh
python3 -B examples/opencode/parity/test/replay.py dist/opencode-parity "$BASE" "$MERGE" --report live.html
cmp requests.html live.html
```

[Replay](test/replay.py) verifies the Git tree IDs of both Blood libraries and the TypeScript encoder and checks the AI package manifest. It builds two private workspaces and calls the original Blood submission function in each. The merge introduced a fallible return. The adapter preserves only the documented unsupported error and rejects other errors. The [reference adapter](test/reference.ts) calls the original Effect implementation. Neither adapter contains model rules. The replay trusts the installed dependencies and the host.

## Read a grade

`dist/opencode-parity --cases` prints the ordered matrix. With no arguments, the program reads a single JSON record from stdin with two arrays, `reference` and `candidate`. Each entry contains a case `name` and a `value` holding the request body or the string `unsupported`. Supply all 31 entries in order. The input limit is 256 KiB.

[The gate](src/grade.blood) checks the SHA-256 of the canonical case matrix, one LF and the canonical reference. It passes the two recordings through [Smithers evaluations](../../../packages/evals) and [exact scoring](../../../packages/scorers). Scoring canonical body digests preserves case, array order and whitespace inside strings. Object key order has no effect. Each encoder has its own step identity so different results count as regressions. Changed scores at the same step would indicate nondeterministic replay.

| Exit | Interpretation |
| --- | --- |
| 0 | Every body and unsupported result matched. |
| 1 | At least one case differed. The JSON report names every mismatch. |
| 2 | Input, reference, execution or output failed validation. Discard any incomplete output. |

The executable grades supplied answers. Only the separate source replay establishes which encoder produced them. For the full library test run, see the [OpenCode Blood profile](../../../docs/opencode.md#check-the-pure-ai-package).
