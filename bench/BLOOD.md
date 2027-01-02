# Predicting Blood assertion failures

The experiment asks whether a previously passing VM trace helps rank the
tests that will fail after an implementation edit. The comparisons fit
logistic regressions in TypeScript/VibeLang and native Blood on the same
examples in the same order. The newest comparison evaluates both the
feature set and the objective used to rank tests.

## Ranking the first failure

On **nine later fixes with failures**, the new static model put a failing test
first nine times, up from five. With prior traces the old and new models each
did it eight times. Traces helped estimate failure probabilities on this
sample. The new text features accounted for the first-place gains. The
training objective alone did not establish an advantage.

Both [TypeScript/VibeLang](https://github.com/smithersai/smithers/commit/ccfd2e5a0529cfefa6d9d2d0691c85bf04b2420b)
and [Blood](../packages/blood/src/learning.blood) trained every arm. The
[report](blood/rankingReport.json) includes separate metrics, per-commit
ranks, the eight score breakdowns and paired intervals. The largest difference
across fit, independent loss and cross-language reload checks was 1.34e-15
or less. The table shows the frozen comparison. Lower losses are better.
MRR averages the reciprocal of the first failure's rank on failing commits.

| Training and evidence | First of 9 | MRR | Log loss | Brier |
| --- | ---: | ---: | ---: | ---: |
| Original static | 5 | .744 | .549 | .181 |
| Original with whole-run traces | 8 | .944 | .489 | .167 |
| Pairwise, three original static overlap features | 6 | .815 | .561 | .189 |
| Pairwise, those three plus three original trace overlaps | 7 | .889 | .480 | .164 |
| New static features, original pointwise fit | 9 | 1.000 | .448 | .145 |
| New features with traces, original pointwise fit | 8 | .944 | .387 | .126 |
| New static features, pairwise | 9 | 1.000 | .502 | .166 |
| New features with traces, pairwise | 8 | .944 | .423 | .144 |

**What changed on the later fixes.** The trace ranker recovered
[BibTeX](https://github.com/anomalyco/blood/commit/ee377f2a561f5b9577351f33a776e872ca8c0315).
The test of comments around values reached a larger fraction of edited
functions and matched changed literals. It lost
[XML](https://github.com/anomalyco/blood/commit/ceeee0d941f6cafa67e98a49c59936a19dc4bd1d).
A broad passing DOCTYPE test covered more edited functions and edges
than the failure at exactly the maximum token length at EOF. Static
features ranked the boundary case first. Branch counts do not record how
close an input was to the limit.

**How much to trust this.** We retrained on all 410 earlier examples
from 59 fixes. The 110 examples used to find the eight misses are now
development data. Before scoring, we fixed the features, optimizer, primary
metric and next [452 first-parent commits](https://github.com/anomalyco/blood/compare/1f7a3e70daf0a86c76dc4e900b9134060b5b3d7b...cb8f80e2937f676319ed6b19220b8dc81750f0a4).
We widened the earlier 19-package filter to all standalone packages with
unchanged, capability-free manifests. We kept the sampling and assertion
rules below. Of 39 single-package fixes with separate implementation and test
edits, 13 passed the manifest filter. One proto fix had no eligible test.
Of 89 selected tests, 88 had a passing baseline and 85 had a valid outcome
after reversing the implementation. The [matrix](blood/ranking.json) records
each exclusion and group count. There were 24 assertion failures across
12 evaluated commits, three of which stayed green. One math fix failed all
three tests. Restricting to the eight commits containing both outcomes gives
4/8 → 8/8 static and 7/8 → 7/8 with traces. The six failing commits in the
original package list give 3/6 → 6/6 and 5/6 → 6/6 respectively. Removing
ten previously observed package and target pairs leaves 75 tests and 23
failures, with 6/9 → 9/9 static and 8/9 → 8/9 with traces.

Ties within 1e-12 of the best score in a tier use uniform random order in
expectation. The 2,000 paired commit bootstrap samples give a 95% interval
of +12.5 to +80 percentage points for the static first-hit change and
−33.3 to +33.3 points for the trace change. The trace log loss reduction
of .066 has interval [−.026, .145]. These small-sample intervals condition
on fitted models. Reversals deliberately retain regression tests from the
fix and oversample touched tests. Results do not estimate recall on
ordinary forward pushes. Keep required checks enabled.

### Why the eight winners were wrong

The old model saw an edited function hit in **both** competing tests on
seven commits and in neither test on the constant edit. It favored the
same passing dotted-tag test on all three HTML commits. On five commits
the largest single term favoring the passing test was the penalty for
decision words. Four winning probability margins were below .005.

Ranks below refer to the earliest failure, using the original 300/110
split with complete traces. The report's `misses` compares the same old
winner and highest-scored failure in each fit. Each contribution is the
weight times the feature difference, failing minus passing, in log odds.

| Fix | First failure, old → new | What distinguished the tests |
| --- | ---: | --- |
| [Math 5f953e48](https://github.com/anomalyco/blood/commit/5f953e48938fb5c3793ff62ebc8e5973c9ac7052) | 2 → 1 | The signed-zero dot test won on simplicity. Overflow cancellation executed a larger fraction of the edited functions. |
| [Color 495c8878](https://github.com/anomalyco/blood/commit/495c8878836069b00651245c9fd1e89362236741) | 5 → 2 | Missing CSS components beat hue wrapping after removing the complexity penalty. A rounding and clamping test still matched more edited words, literals and functions. No feature links the `none` token to its parsed zero. |
| [CountMin 45d2d485](https://github.com/anomalyco/blood/commit/45d2d48567f69667f0a2520eebbc5833ba8d3ff6) | 3 → 1 | A merge test beat rejection of an all-zero row. Even `while` in a comment cost the latter .080 log odds against a .015 margin. The failing case covered more edited edges. |
| [Bloom 8efd699f](https://github.com/anomalyco/blood/commit/8efd699f110f88c41664cd6dfca1b3dfd6c694e0) | 2 → 1 | The HLL wire test dominated event volume. A counting helper took 1,639,982 of 1,643,830 events in the saturation case. Coverage within edited functions exposed its relevant branches. |
| [BibTeX dc3735e3](https://github.com/anomalyco/blood/commit/dc3735e35d25b3339aa3eaf8be991cc98073883e) | 2 → 1 | Identifier syntax beat CR/LF handling by .00009 probability. CR/LF and repeated commas both failed. The line-ending case reached more edited functions and edges. |
| [HTML a689a544](https://github.com/anomalyco/blood/commit/a689a544b0a0c28e718d8227a200cb0dbfde0e96) | 5 → 1 | A raw-text tag list changed outside functions. Names and literals such as `iframe` and `xmp` surfaced a failing test even with no edited function hit. |
| [HTML b4d4f037](https://github.com/anomalyco/blood/commit/b4d4f037283545d54e4d29d53447956be6077a9b) | 2 → 1 | The table and stray end-tag test took more VM steps. Its edited branch coverage and input literals identified the relevant path. |
| [HTML a8066bb2](https://github.com/anomalyco/blood/commit/a8066bb2da8bbb57528a39b7a5280c0babb58108) | 6 → 1 | Decision words hid the first-newline test. Its name and edited edges connected the change to pre, listing and textarea. |

The new trace model recovered seven misses and lost
[CSV 2093d1c3](https://github.com/anomalyco/blood/commit/2093d1c3995a208e555af006f53668e43763f94e).
A broad block-seam test covered more edited edges than the post-finish
case, which fell from first to third. This moved development performance
from 9/17 to 15/17 with traces and from 9/17 to 13/17 static.

### Train and use the ranker

Add `rankGroups` to `smithers.blood.dataset.v1` to specify the positive
sizes of contiguous training groups in commit order. For example,
`[3, 2, 1]` partitions six training examples. The counts must cover
`train` exactly. Omit the field or set it to `null` for the original
pointwise logistic fit. Holdout labels never enter the optimizer.

Each of the 51 mixed training commits contributes equal total weight,
split over all its failing versus passing pairs. At least one mixed commit
is required. The trainer minimizes logistic loss on score differences
for 80 full-batch steps with learning rate .5 and L2 coefficient .1.
It then centers the scores and calibrates an intercept and nonnegative
slope against **all training examples** for 300 steps with learning rate
.8 and slope penalty .001. A zero slope would erase the order. In this
edge case the trainer retains the original scores centered on the base
log odds. This guard left every measured fit unchanged. Calibration folds
into the same 10 or 19 portable weights.

The [extractor](blood_relevance.py) defines the `editRelevance.v1` column
order. The nine static inputs cover reachability, inverse distance, function
mentions and recall, token Jaccard, changed-word recall, name overlap,
literal overlap and changed-word precision. It differences word counts
within implementation hunks, preserving digits and escaped controls.
Only baseline test text contributes. The nine additional inputs describe
edited function hits, event and branch shares, fraction of edits executed,
local call share, fraction of visited functions edited, directed edge
coverage across visited edits, highest such coverage in one function
and the largest single edited function's local call share. Edge coverage
uses distinct taken edges divided by available edges. Empty ratios give
zero. A hit indicates execution of a function containing a change, with
no guarantee that the specific changed expression ran.

**Post-evaluation parser check.** The original extractor read until the
next test declaration. This could include later helpers or split a test
name containing a brace. The published weights use the corrected block
boundaries. The correction changed 70 earlier and eight later static
vectors. We retained the original comparison as `ranked` in the report
and recorded the corrected fit separately as `scoped`. Static first hits
stayed at 9/9 with log loss .495 and Brier .162. Trace first hits stayed
at 8/9 with log loss .418 and Brier .141. The XML failure moved to third
place, giving MRR .926. This is a sensitivity check on the same holdout.

After the [build steps](#reproduce-the-trained-models), use the linked
TypeScript revision or a later one with ranking support. The offline
runner emits the corrected dataset, report and both model requests.
Each CLI checks the other's model on all 85 predictions.

```sh
python3 -B bench/blood_rank.py bench/blood "$TS" dist/smithers-ci --output dist/rank
node "$TS" predict blood fit < dist/rank/rankingDataset.json
dist/smithers-ci predict blood fit < dist/rank/rankingDataset.json
```

For a proposed edit, use a trusted baseline and proposal with an unchanged
package manifest. Collect the changed implementation paths in the baseline
package. Substitute your path for `src/limit.blood`. The
[static weights](blood/rankedStatic.json) score all named candidates in
`evidence.change.candidates` order without running tests. Sort the returned
probabilities descending with the corresponding target names.

```sh
CLI="$PWD/dist/smithers-ci"
(cd before && "$CLI" predict blood collect demo 100 -- src/limit.blood) > dist/static.json
python3 -B bench/blood_matrix.py bench/blood/rankedStatic.json before after dist/static.json > dist/request.json
"$CLI" predict blood infer < dist/request.json
node "$TS" predict blood infer < dist/request.json
```

With passing [whole-run coverage](#recapture-whole-run-coverage), use
[ranked.json](blood/ranked.json) and the matching trace report. This
scores only the targets in `evidence.traces` order. Keep each model paired
with its own feature order. Neither command changes live scheduling.

To rebuild the matrix from source, extend the historical Git mirror through
`cb8f80e2937f676319ed6b19220b8dc81750f0a4` and recapture the earlier
receipts as described below. Run from this repository with the same
instrumented compiler. The replay writes private receipts under `dist`.
Compare the new file with the checked-in matrix before interpreting a refit.

```sh
PATH="$PWD/dist/coverage/bin:$PATH" python3 -B bench/blood_rank_prepare.py \
  dist/source.git bench/blood dist/receipts dist/fresh dist/ranking.json \
  --cli dist/smithers-ci --workers 4
cmp dist/ranking.json bench/blood/ranking.json
```

## Whole-run results

Complete function and branch counts reduced holdout log loss by **3.13%
against static analysis** and **8.15% against the 256-event history**. The
first choice was a failing test on 9 of 17 failing commits in all three
arms. The uncertainty intervals include zero. Keep the classifier
experimental and continue running required checks.

Both [implementations](blood/comparison.json) gave these results on the
same 110 held-out tests, including 27 failures. The training set contained
300 tests. The largest discrepancy across the weight, prediction, inference
and independent loss checks was 1.78e-15.

| Prior evidence | Log loss ↓ | Brier score ↓ | Failing test first ↑ |
| --- | ---: | ---: | ---: |
| Static analysis | 0.531959 | 0.173578 | 9/17 |
| Static plus 256-event history | 0.561055 | 0.179561 | 9/17 |
| Static plus whole-run function and directed edge counts | **0.515322** | **0.167725** | 9/17 |

Brier score fell 3.37% against static analysis and 6.59% against truncated
traces. The 95% paired intervals for the absolute reduction in log loss
were −0.0501 to +0.0700 against static and −0.0266 to +0.1270 against the
tail. The corresponding Brier intervals were −0.0045 to +0.0169 and
−0.0062 to +0.0309. These comparisons reuse the earlier holdout and
measure reversals of known fixes.

**What changed.** Of 410 passing baselines, 409 had truncated histories.
The [compiler patch](../packages/blood/compiler/blood-0.0.30.patch) counted
all 1,971,487,984 events before ring eviction. The original tails contained
104,793 events. All their retained events matched the replay. Edited
functions appeared in 271 observations with full coverage and 111 with
history alone.

| Across the 410 baselines | Retained histories | Whole runs |
| --- | ---: | ---: |
| Calls | 3,878 | 46,473,752 |
| Branch transitions | 15,639 | 320,326,649 |

Per-test inventories summed to 34,152 executed functions out of 477,399
and 398,841 traversed edges out of 6,940,091. Each test has its own
compiled program including the runtime. These sums count shared code
more than once. The [coverage guide](../packages/blood/ANALYSIS.md#whole-run-counters)
explains zero hits and build-local identities.

**Does the extra edge detail matter?** A separate control used all events
with the original destination-only definition of a branch. It achieved
0.515121 log loss, 0.167558 Brier and 10/17 first hits. Most of the
observed loss reduction came from recovering earlier activity. Separating
predecessors added no measurable gain here. The saved whole-run classifier
uses directed edges.

**Other slices.** On the 90 holdout tests absent from training, whole-run
log loss was 0.584210 versus 0.612260 for static. First hits fell from
11/17 to 9/17 on that subset. Across 246 expanding-window predictions,
log losses were 0.464745 static, 0.455670 truncated and 0.441694 whole-run.
The 27 forward holdout tests all passed. Static had lower log loss there
(0.195196 versus 0.202585 for whole-run), and that sample cannot measure
failure detection.

## Original 256-event experiment

**Adding VM history did not reliably improve predictions.** Both
implementations produced the same result to the precision shown. Among
62 candidate fixes, 59 yielded 410 paired observations across 18 packages.
The oldest 41 usable fixes supplied 300 training rows with 48 failures.
The newest 18 supplied 110 holdout rows with 27 failures.

| Holdout measure | Static | Static plus steps and truncation | Static plus 256-event history |
| --- | ---: | ---: | ---: |
| Log loss, lower is better | 0.531959 | 0.530700 | 0.561055 |
| Brier score, lower is better | 0.173578 | 0.173147 | 0.179561 |
| Failing test first, higher is better | 9/17 | 8/17 | 9/17 |

Adding all nine trace columns increased log loss by 5.47% and Brier score by
3.45%. For static loss minus trace loss, the 95% paired intervals were
−0.0846 to +0.0309 for log loss and −0.0235 to +0.0138 for Brier score.
On 90 held-out tests absent from training, log loss rose from 0.6123 to
0.6433. The expanding-window comparison went the other way. Across 246
predictions, log loss fell from 0.4647 to 0.4557 and first-hit rate fell
from 50.0% to 46.9%. Its loss interval also includes zero.

The largest observed discrepancy in the numerical checks was 1.34e-15
or less. A material limitation is the trace window. Of 410 baseline
observations, 409 were truncated. The retained histories describe 104,793
of 1,971,487,984 VM events. The whole-run experiment above measures
what the discarded events contributed.

The unmodified forward audit had **zero failures in 108 observations**,
including 27 on the holdout side. Failure recall and first-hit rate cannot
be estimated from these cases. Keep the models experimental and retain all
required tests.

The results apply to the sampled reversals. A fix often adds a regression
test that did not exist when the bug was introduced. Keeping that test while
reverting the implementation measures sensitivity to a known regression.
These probabilities are unsuitable for skipping checks or estimating the
ordinary failure rate. The separate forward sample tests unchanged cases on
unmodified parents and children.

## Reproduce the trained models

Use Blood 0.0.30, Python 3.9 or newer and a working
[Smithers checkout](https://github.com/smithersai/smithers/tree/ccfd2e5a0529cfefa6d9d2d0691c85bf04b2420b)
with its workspace dependencies installed. The benchmark used Node 26.15.1.
From the root of smithers-blood, set `TS` to the JavaScript entry point
in that checkout. No upstream source or network access is needed to refit
the [frozen examples](blood/dataset.json).

```sh
TS=../smithers/packages/ci/bin/smithers-ci.mjs
blood pkg fetch
mkdir -p dist
blood build --dev ci.main -o dist/smithers-ci
python3 -B bench/blood_benchmark.py bench/blood "$TS" dist/smithers-ci --output dist/comparison
python3 -B bench/blood_comparison.py bench/blood "$TS" dist/smithers-ci --output dist/coverage-fit
python3 -B bench/test_blood_benchmark.py dist/smithers-ci
```

The [refit checks](test_blood_benchmark.py) verify the dataset digest,
column order, fitted weights, first prediction and holdout losses with
the native CLI. The [Blood unit tests](../packages/blood/src/learning_tests.blood)
also cover malformed inputs and the boundary between static and trace
features.

The [whole-run comparison](blood_comparison.py) binds the
[additional features](blood/coverage.json) to the exact bytes of the
dataset and manifest. In each direction, entries follow the manifest
order. They supply columns 11 through 18 plus a destination-only control
for column 14. The first ten columns and all labels come from the original
matrix. Only the forward holdout enters this comparison. Both CLIs refit
the models. The script checks the previous weights and verifies that each
CLI can score the other implementation's weights. It writes
`wholeRunDataset.json`, `wholeRun.json` and `comparison.json` under the
output directory.

The [original driver](blood_benchmark.py) runs both `fit` commands on the chronological holdout, a
counter-only ablation and three expanding-window splits. It recomputes both
losses independently. Each `infer` command then scores the other runtime's
weights. A discrepancy above 1e-12 fails the run. Compare the resulting
report with [the recorded scores](blood/report.json). The reported maximum
difference also includes the independent loss checks.

Each command is independently usable. Both return JSON on standard output.
The checked-in requests include the first holdout vector as an example.

```sh
node "$TS" predict blood fit < bench/blood/dataset.json
dist/smithers-ci predict blood fit < bench/blood/dataset.json
node "$TS" predict blood fit < dist/coverage-fit/wholeRunDataset.json
dist/smithers-ci predict blood fit < dist/coverage-fit/wholeRunDataset.json
node "$TS" predict blood infer < bench/blood/staticOnly.json
dist/smithers-ci predict blood infer < bench/blood/withTraces.json
```

A `smithers.blood.dataset.v1` document has a nonempty `objective`, `train`
and `test`. Each example has `x`, an array of 18 finite numbers in [0, 1],
and `y`, 0 or 1. Include both classes in training. The fit report gives
intercept-first weights, probabilities in holdout order, Brier score and
natural-log loss. A `smithers.blood.model.v1` request uses the same objective,
either set of weights (10 or 19 numbers) and `rows`, an array of 18-number
vectors. Both documents carry the version in `schema`. Static inference
ignores the last nine inputs, which may be zero-filled.

For an exploratory prediction on a standalone package, first collect a
[passing report](../packages/blood/README.md) in the baseline directory.
Supply exactly the implementation paths that will change. Use trusted
snapshots with an unchanged manifest. The adapter reads the source files
and report locally. It trusts the report's association with the baseline.
Keep it private. Predictions follow `evidence.traces` order.

```sh
python3 -B bench/blood_matrix.py bench/blood/withTraces.json before after prior.json > dist/request.json
dist/smithers-ci predict blood infer < dist/request.json
node "$TS" predict blood infer < dist/request.json
```

For whole-run inference, use [wholeRun.json](blood/wholeRun.json) in
place of `withTraces.json`. The adapter checks the model's `featureSet`.
Whole-run weights require a validated prior inventory, even if the ordered
history happens to be short. Older model files select the original window.

## Recapture whole-run coverage

The [coverage compiler](../packages/blood/README.md#collect-whole-run-coverage)
is needed only to recollect observations. Build it under `dist/coverage`
using stock Blood 0.0.30. Use the Git repository from the historical replay
below and the existing manifest. Work in an isolated directory on trusted
inputs. Each command runs from the repository root.

```sh
PATH="$PWD/dist/coverage/bin:$PATH" python3 -B bench/blood_coverage.py \
  dist/source.git dist/smithers-ci bench/blood dist/receipts --workers 5
python3 -B bench/blood_whole.py dist/source.git bench/blood dist/receipts dist/coverage.json
```

The first command runs VM tests offline on the original passing baseline of every
selected case, including the forward holdout. It resolves the exact target
hashes and requires the native plugin to validate each VM result. The VM
has 450 seconds per trace and the subprocess has 480 seconds. A failed
collection leaves the experiment incomplete. Rerunning resumes from saved
groups. Keep receipts private and separate by compiler build.

The second command requires the same event totals, retained lengths and
predictor values as the original replay. For this run we also compared
every retained event and step count with the archived receipts. To repeat
that check, pass `--original DIR` with the original reversal and forward
JSON directories at `DIR/run` and `DIR/forward`. Compiler hashes can
vary by build. To evaluate a fresh capture, copy the original dataset and
manifest plus both original model files to a new directory, place the
new `coverage.json` there and pass it to `blood_comparison.py`.

## Historical sampling

[The manifest](blood/manifest.json) records the pinned source range, candidate
commits, parents, package paths, compiler hash, per-commit counts, test
identities, split and matrix digest. Each identity is the SHA-256 of the
UTF-8 string `file#qualifiedName` within a package. Read the rows in group
order, skipping groups with zero observations. The holdout starts at the
zero-based `firstTestGroup` index. Only derived features and labels are
needed to refit. Source, raw VM reports and test names stay out of the dataset.

1. Walk the first 2,200 first-parent commits back from the pinned
   [Blood revision](https://github.com/anomalyco/blood/commit/1f7a3e70daf0a86c76dc4e900b9134060b5b3d7b).
   Process them oldest first. Select subjects starting with `fix` that change
   both test and implementation Blood files under one package from the
   explicit 19-package list in [blood_history.py](blood_history.py). Require
   a stable standalone manifest with an empty capability list. Test filenames
   must have a separate `test` or `tests` component. Commit text only controls
   inclusion. It never sets the failure label or enters the classifier.
2. Within the changed test files, sort eligible named tests by a digest of
   revision, NUL and name. Take at most three added or edited cases and six
   unchanged cases per fix. Use simple top-level quoted test declarations.
   Exclude ambiguous command operands. Test sections end at the next matched
   declaration, so adjacent helper edits can affect sampling.
3. Collect checked reachability and passing VM traces on the fixed package.
   The native plugin validates compiler reports and test identities. Replace
   only the edited implementation files with their parent versions, retaining
   the fixed tests. Execute the same targets on the resulting package.
4. In the separate forward audit, select up to two unchanged tests per fix
   before observing outcomes. Trace the original parent and run the unmodified
   child. Evaluate the frozen models only beyond the same time boundary.
5. Require one uncached VM execution per side. Accept a completed pass or an
   explicit failed assertion on the trial. Exclude missing tests, refused
   execution, other stops, build failures and timeouts. The paired comparison
   is conditional on a usable baseline trace. It cannot measure performance
   for tests with no prior trace.

To reconstruct the data, use a Git repository containing the pinned revision
and at least its 2,199 first-parent ancestors. Only regular Blood blobs are
copied into temporary package roots. Use an isolated build environment for
historical source. VM test runs are offline. The two receipt directories
contain test identities and events. Use fresh directories after changing the
collector or compiler. A rerun resumes existing receipts. In the original cohort selection each compiler
process has a 30-second timeout, so load and platform can change eligibility.
The recorded run used five reversal workers and two forward workers on a
MacBook Pro. Set `--workers` to adjust parallelism. Use the frozen matrix
for exact model comparisons.

```sh
git clone --bare --filter=blob:none --single-branch --branch dev https://github.com/anomalyco/blood.git dist/source.git
python3 -B bench/blood_history.py dist/source.git dist/smithers-ci dist/reversals --workers 5
python3 -B bench/blood_history.py dist/source.git dist/smithers-ci dist/forward --forward --workers 2
python3 -B bench/blood_prepare.py dist/source.git dist/reversals dist/forward dist/fresh
python3 -B bench/blood_benchmark.py dist/fresh "$TS" dist/smithers-ci --output dist/comparison
```

## Features and scoring

[The extractor](blood_matrix.py) computes features from the prior source,
the proposed implementation diff and the earlier passing observation. No
trial trace, test edit, verdict, commit message, date or test identity is a
feature. The first nine columns form the static baseline.

| Columns | Measurements in order |
| --- | --- |
| 1–2 | Compiler reachability, then 1 / (1 + distance) or zero when unreachable |
| 3–5 | Test identifier count, assertions and control-flow keywords |
| 6–9 | Any edited function mentioned, fraction mentioned, test/edit identifier Jaccard overlap, added plus removed lines |
| 10–11 | Total VM steps and trace truncation flag |
| 12–15 | Distinct local functions, calls, distinct symbol/branch destinations and branch share |
| 16–18 | Any edited function observed, fraction of events in edited functions and fraction of branches in edited functions |

Columns 3, 4, 5, 9, 10, 12, 13 and 14 use log(1 + count) divided by
log(1 + cap), capped at one. The caps are 1,024, 32, 32, 2,048, 10 million,
64, 128 and 128. Inputs are rounded to nine decimal places. Identifier
matching and function boundaries are lexical approximations. Names must
be unique in the baseline to count as edited functions. A VM trace retains
up to the last 256 events. A missing event cannot establish non-execution.

For the whole-run arm, column 11 is zero because no counts were lost.
Columns 12–18 use the entire run. Column 14 counts distinct executed
(function ID, source block, target block) edges. The destination control
keeps the original (symbol, target) definition while using all events.
The caps stay fixed across arms. Unvisited functions and untaken edges
remain in the inventory and contribute zero to the execution counts.

For each arm, initialize the intercept to training log odds and all slopes
to zero. Run 300 full-batch logistic gradient updates at learning rate 0.8
with L2 gradient 0.001 times each slope. The primary evaluation fits on the
oldest 70% of usable reversal commits, rounding down. The remaining groups
form the holdout. No evaluation example updates the saved weights.

Brier score and log loss average over tests. First-hit rate averages over
commits with a failure, giving uniform credit for ties within 1e-12. A
positive improvement means lower loss or higher first-hit rate. Intervals
use 2,000 paired resamples of whole evaluation commits with seed 816,
conditional on the fitted models. Nearby commits and repeated tests can
be correlated. The intervals do not account for training uncertainty.

The report separately excludes targets seen in training, masks all trace
columns except steps and truncation, and pools three later windows after
training on the first 40%, 60% and 80% of usable commits respectively.
These checks overlap the main holdout. Each measures sensitivity to an
evaluation choice.
