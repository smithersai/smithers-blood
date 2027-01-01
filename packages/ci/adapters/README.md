# CI adapters

## Read a local checkout

[Git](src/git.blood) needs filesystem and process capabilities. Supply an absolute, canonical checkout and a fresh directory name under an existing private parent outside that checkout. Use `git.isolate(path, checkout, "local")` to capture the committed HEAD. Call `git.cleanup(snapshot.repo)` on exit, including on failure.

Isolation uses a full local bare clone without hardlinks, alternates, remote access or inherited credentials. It needs disk space for a second copy of the local object database. A partial clone must already have the objects needed for analysis. Uncommitted edits and untracked files stay out of the snapshot. Each subsequent sync gets a new snapshot.

* [first_parents](src/git_objects.blood) takes the newest requested suffix and returns it oldest first. Ask for one extra commit to identify the boundary. The maximum is 100,000. Merge patches compare with the first parent explicitly.
* [list_tree](src/git_objects.blood) preserves tabs and newlines in paths. [read_blobs](src/git_blobs.blood) reads a bounded batch with strict UTF-8, 256 KiB per object and 64 MiB total by default. Use `read_blob_bytes` for binary data.
* [materialize](src/git_isolate.blood) creates a separate detached worktree. The caller owns that directory. A tracked symlink becomes an ordinary file. Materialization grants no permission to execute repository code.

Run `blood test --guard --engine native --all-reaching packages/ci/adapters/src/` with Git at `/usr/bin/git`. The [Git tests](src/git_tests.blood) create temporary repositories, including a merge and a detached linked worktree. They exercise missing objects, early subprocess exits, checkout preservation, path ownership and cleanup.

## Inspect a tree without running its commands

Use [read_tree](src/observation.blood) with the tree ID returned by `commit_info`. It reads selected manifests and workflows up to 256 KiB. Other paths retain Git object identities, and symlinks and submodules are excluded. The [registry](src/languages_inventory.blood) and [planner](src/languages.blood) compute build units, inputs and outputs.

Use [inspection_of](src/observation_inspection.blood) for a permissive reference preview. Use `strict_inspection_of` for a local decision. The latter refuses malformed jobs, duplicate labels, ambiguous origins and checkout escapes. GitHub's explicit `${{ runner.temp }}` is a known hosted location. Its obligation remains in the plan with a blocker, and the affected units lose their local command declarations.

The [workflow tests](src/observation_tests.blood), [tree tests](src/observation_git_tests.blood) and [language tests](src/languages_tests.blood) cover those boundaries and stable digests. A check declaration is data. No repository script runs during inspection.

## Convert authenticated measurement evidence

The [build adapter](src/build.blood) accepts a private synthesized workspace only when the engine explicitly confirms isolated discovery and returns no repository package files. Validate the engine's evidence with [decode_evidence](src/build_evidence.blood). Use [measurement](src/build_replies.blood) with the outstanding demand and the issuing host's identity to construct a reply. Preserve the lookup records for subsequent invalidation.

The [recorder](src/recorder.blood) interprets a transcript from a trusted sensor. Supply a real VM guard result separately. Relative trace paths require an absolute POSIX working directory. Unknown, incomplete and out-of-scope observations cannot establish confinement.

A result binding detects a change to the represented plan, action key or outputs. It cannot independently establish that the action key and outputs describe real execution. Only an authenticated runner can supply those facts and the original proof identity for a warm hit. These adapters do not launch a sensor, trust self-reported measurements or turn on CLI promotion.

See [proof and lookup tests](src/build_tests.blood), [evidence validation](src/build_validation_tests.blood) and [recorder fixtures](src/recorder_tests.blood). The tests cover both complete and mixed evidence, invalid cache receipts and unobserved reads.
