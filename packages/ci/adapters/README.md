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
