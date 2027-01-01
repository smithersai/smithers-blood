# Merge queue

With Blood 0.0.30 on macOS or Linux, run `blood test --engine native` from this directory. The tests replay a successful landing, a concurrently advanced main, retry exhaustion and a failed journal append. They require no external services or host capabilities.

Start with `merge_queue.State {}` and a `Config` containing nonempty required checks. Feed observed events to `step`. Use `plan` for the next decision or provide a `Journal` and call `advance` to append it before applying it. Retry a failed append against unchanged state. An authorized push still needs a matching land event after its external operation succeeds. An empty required list never goes green.

This ports the in-memory Basic, Step, Predict and planning rules from Smithers. It has its own Blood types and JSON representation. Persistence, compaction, JJ, CI workers and fixer adapters are external. It does not import TypeScript snapshots or include the upstream Lean proofs.
