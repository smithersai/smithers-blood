# Predicting Blood assertion failures

The experiment asks whether a previously passing VM trace helps rank the
tests that will fail after an implementation edit. It trains two logistic
classifiers per language. Both see the same tests in the same order. The
only difference within each pair is access to the last nine columns.

## Results

**Adding VM history did not reliably improve predictions.** Both
implementations produced the same result to the precision shown. Among
62 candidate fixes, 59 yielded 410 paired observations across 18 packages.
The oldest 41 usable fixes supplied 300 training rows with 48 failures.
The newest 18 supplied 110 holdout rows with 27 failures.

| Holdout measure | Static | Static plus steps and truncation | Static plus full feature set |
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
of 1,971,487,984 VM events. These results leave open what complete call
or branch coverage would contribute.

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
[Smithers checkout](https://github.com/smithersai/smithers/tree/2ebc9b46650f2ad6c37c96d233cae7f17acb2c26)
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
python3 -B bench/test_blood_benchmark.py dist/smithers-ci
```

The [refit checks](test_blood_benchmark.py) verify the dataset digest,
column order, fitted weights, first prediction and holdout losses with
the native CLI. The [Blood unit tests](../packages/blood/src/learning_tests.blood)
also cover malformed inputs and the boundary between static and trace
features.

The driver runs both `fit` commands on the chronological holdout, a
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
collector or compiler. A rerun resumes existing receipts. Each compiler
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
