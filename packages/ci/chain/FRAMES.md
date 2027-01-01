# Resident derivation frames

For a host processing a succession of commits on one trusted line, `ci.chain.derive.Line` owns the accepted state, a rolling index of its spine and the current frame digest. Each successful append canonicalizes one new spine entry. The existing public `derive`, `derive_wire` and `resume` functions retain their original signatures and frame bytes.

## Choosing a protocol

| Operation | Legacy functions | Resident line |
| --- | --- | --- |
| Begin | `ci.chain.derive.derive(state, commit)` | `line.derive(commit)` |
| Resume | `ci.chain.derive.resume(state, frame, answer)` | `line.resume(frame, answer)` |
| Frame.before | `ci.chain.core.state_digest(state)` | `ci.chain.core.frame_digest(state)` |
| Completion | `Result.Done` returns the next state | `LineStep.Done` updates the owner and returns verdict and decision |
| Refusal | `unchanged` is the full state digest | Same |

Pass an authenticated state to `ci.chain.derive.Line.open(move state)`. Decode wire commits first with `ci.chain.commit.decode_commit`. Read `line.state()` through a borrowed view. `line.into_state()` consumes the owner. When a separate reducer such as `reduce` changes state, open a fresh owner from its result. There is no API to install a cached digest or mutate the state through its view.

The following caller consumes available, previously authenticated replies by key. With no reply for the next demand it returns `.Need` and leaves the accepted line intact. The separate native comparison compiles this example.

```blood
namespace example;

pub fn advance(mut line: ci.chain.derive.Line, commit: ci.chain.classifier.Commit,
    replies: Map<str, ci.chain.core.Answer>) -> ci.chain.derive.LineStep fails { ci.chain.EncodingError } {
    let step = line.derive(commit)?
    while step is .Need { key, resume: frame, .. } {
        let .Some(reply) = replies.get_view_str(key) else { break }
        step = line.resume(frame, reply)?
    }
    move step
}
```

Keep the frame and protocol choice in trusted host storage. An evidence provider supplies only the requested answer. A digest binds a frame to a state. It cannot authenticate the frame's commit, phase or provenance. Continue a saved legacy frame with the legacy API. For a resident restart, reconstruct the line from the corresponding authenticated checkpoint before passing the saved frame to `line.resume`. Exchanging protocols or changing any bound field yields `stale_frame`. Do not rewrite `before` or retry under another protocol.

## What the host persists

`ci.chain.core.state_json` and `state_digest` still cover the complete state. Journal entries, proofs, issuer rules and checkpoint schemas are unchanged. Public line signing policy participates automatically wherever present. The index and cached row bytes have no JSON decoder. Reopening a checkpoint, persisting a new one and computing refusal identities can each require a full history traversal.

The reference is Smithers `1737ced2cff41827520e37a5a20c4cef7bb518ce`, in `packages/ci/src/chain/ModelState.ts` and `Derive.ts`. With `D` denoting the existing canonical digest, the empty spine is `D(["spine"])`. Each entry produces `D([prior,D(entry)])`. The frame identity is `D(["frame",header])` with only the top-level spine replaced by that rolling digest. Incident spines and other nested fields remain in the header.

The owner validates the original commit, complete history, frame shape and evidence before preparing an update. It temporarily detaches history only for the two transitions which hold an arrival or append an entry. It restores history before propagating errors and publishes a candidate only after all fallible checks. Existing history is moved into the next state. Admission still scans commit identities for duplicates. The rest of the header still has a processing cost.

Classifier pending vectors can dominate the header. For a retained row, the private index reuses a canonical fragment only after checking the exact decision, revision, unit, cell count, presence of each cell and every floating-point bit against the previous owned row. A shift in the window is only an index hint. Changed rows are re-encoded. Labels and the remaining header are always re-encoded. `ci.chain.core.frame_digest` is a separate reconstruction path which uses no pending fragments.

Both pre-canonical and canonical snapshots are limited to 8 MiB and 750,000 JSON values, as in the trusted checkpoint writer. The resident budget counts detached entries, retained rows and separators as well as the visible header. Resource exhaustion leaves the prior line untouched. Ambiguous raw cache observations are refused before canonicalization. These checks do not expand external ingress limits. Callers remain responsible for validation, signing policy and atomic durable writes.

## Reproduce

Use Blood 0.0.30 with the workspace dependencies available. From the repository root, run the focused checks.

```sh
blood check --all-errors packages/ci/chain/src
blood lint packages/ci/chain/src/frame*.blood packages/ci/chain/src/derive_v4.blood
blood test --guard --engine native packages/ci/chain/src/frames_tests.blood
blood test --asan --engine native packages/ci/chain/src/frames_tests.blood
```

The standalone test builds an independent caller. It tries four invalid uses at compile time, then compares every synthetic fold with legacy Blood and the original TypeScript digest functions. Supply a read-only directory containing `Math.ts` and `ModelState.ts` at the pinned revision. Only the pinned digest excerpts are executed. Bun runs without installing dependencies or reading env files. Use `--policy` on a checkout with the public line signing policy to test both the absent and present configurations. It also checks that removing the policy, changing its public key ID or altering its requirement invalidates a saved frame.

```sh
python3 packages/ci/chain/test/frame_reference.py /path/to/packages/ci/src/chain --policy
python3 packages/ci/chain/test/frame_reference.py --benchmark
```

The release benchmark mirrors the P41 depth probe in `test/stage7/Latency.test.ts`. Its synthetic four-way dependency tree has 100 targets and 62 host signals per target. It uses seeds 6301 and 6302, 20 warmups with verified outcomes and 80 additional accepted commits. At each depth it samples nine distinct candidate successors of the same tip and times three matching legacy folds for comparison. The timed interval includes evidence construction, derivation, both resumes, the next index, and the real factory decision, status and count projections. Skipped targets remain incomplete. Fixture generation, independent branch cloning and cross-checking checkpoint digests are outside that interval.

The upstream growth threshold is a depth-100 median at most **1.5 times** the depth-20 median. The script prints every sample, both medians and whether this threshold was met. Scheduling and compiler load affect measurements. This probe covers the growth comparison only. The 1,000-change latency gates and first-attach measurement require separate runs.

### Measure scoring, visibility and first progress

The [latency probe](test/frame_latency.py) builds a separate release consumer with no repository or network access in the measured operations. It checks 1,000 successors of the same warmed line, each with 100 targets. Each branch ends at depth 21. It rotates through prioritize-only, candidate and baseline modes. The [reference calculation](test/frame_latency_oracle.ts) uses digest-checked excerpts from [Smithers 1737ced2](https://github.com/smithersai/smithers/tree/1737ced2cff41827520e37a5a20c4cef7bb518ce/packages/ci). Omit `--reference` to compare directly with the saved digest.

```sh
BLOOD_JOBS=1 python3 packages/ci/chain/test/frame_latency.py --samples --reference "$SMITHERS/packages/ci"
python3 packages/ci/chain/test/frame_attach.py "$PWD/dist/smithers-ci"
```

The first probe checks ordered inputs, feature and score digests, selected counts and outcomes for the 20 warmups and 1,000 measured successors. It rejects abstentions and requires skipped targets to remain incomplete. Input generation and branch cloning finish before the timers start. Scoring measures the classifier alone. The independent commit timer covers acceptance and projection into factory status. The respective 95th percentile limits are 200 and 500 ms.

The [CLI probe](test/frame_attach.py) uses a private three-commit Git repository and 30 fresh SQLite stores. It starts the timer before launching synchronous `attach` and stops after decoding the first progress event from a second process running `watch --after 0 --once`. That includes all three commits and both process starts. The upstream asynchronous client can observe progress earlier. The CLI probe checks a two-second limit at the 95th percentile. Both probes use nearest rank and print the maximum separately.
