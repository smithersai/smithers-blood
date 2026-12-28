# PORT-4041: continue an edited workflow

**Who and what.** Smithers Blood is a developer tool: a durable engine for agent workflows. Its
expensive part is the calls, minutes and money each. The job it leaves undone is the most
ordinary one, which is to change a step and carry on.

**Today.** A run is bound to one definition. Resubmitting it with any edit, including a
concurrency change or a fix to the step that failed, returns `plan_changed`. `create-root-fork`
requires the source definition, so it can replace a recorded result but not a step. The remaining
route is a new run that repeats every call and every outside effect.

**Here.** `continue_run.py` takes the edited definition and the earlier runs, keeps every recorded
result that still answers it, and runs the rest. The smithers-blood executable is unmodified and
does all execution. Finished continuations are ordinary runs that it can replay and fork.

## Try it

```sh
B=/path/to/smithers-blood; mkdir -p /tmp/p4041/obs; S=/tmp/p4041/s.db
$B database migrate --state $S --json
echo '{"runId":"draft","hostId":"me","definition":{"name":"Notes","steps":[
 {"node":{"id":"read","kind":"step","priority":0,"dependsOn":[]},"action":"echo-input","input":"hours of reading"},
 {"node":{"id":"report","kind":"step","priority":0,"dependsOn":["read"]},"action":"fail"}]}}' | $B workflow-example $S /tmp/p4041/obs
echo '{"runId":"fixed","from":["draft"],"hostId":"me","definition":{"name":"Notes","steps":[
 {"node":{"id":"read","kind":"step","priority":0,"dependsOn":[]},"action":"echo-input","input":"hours of reading"},
 {"node":{"id":"report","kind":"step","priority":0,"dependsOn":["read"]},"action":"summarize"}]}}' > /tmp/p4041/edit.json
python3 continue_run.py plan $B $S /tmp/p4041/obs < /tmp/p4041/edit.json   # what would be kept, and why not
python3 continue_run.py run  $B $S /tmp/p4041/obs < /tmp/p4041/edit.json
```

Requests take `runId`, `hostId`, `definition`, `from`, and optionally `payload`, `allowEffects` (step
IDs) and `history: true` (also reuse from the last 200 runs of the same flow). Ask again with the
same request to resume after an approval, a failure or a crash.

## Reuse rule

A result is kept when the step ID, action, resolved input, and the ordered dependency IDs and values
all match a recorded call, and the current executable derives the same plan key for the source run,
which binds its action versions. That is all a handler receives except the run ID and attempt number.

- When an edited step gives its old answer, the steps behind it are kept as well. That needs the
  answer first, so the work goes to the engine in waves. The default `eager` policy only waits behind
  steps the user edited. `--policy content` always waits, for the fewest possible calls.
- An approval carries over only if everything it depended on is unchanged.
- An irreversible step that already ran is kept, or refused with `effect_already_crossed` until it is
  named in `allowEffects`. It is never repeated silently.
- A run is created as an opaque record, seeded through `attempts admit` and `attempts settle`, and
  given its plan in one transition. A watcher cannot start it half-seeded.

## Results

`bench.py`, Linux x86-64, 4 shared cores, scale 0.4, median of 3. The flow has 22 steps and runs 4 at
once. **Calls are simulated waits of 160 to 600 ms**, so the call counts carry over to real agents and
the seconds do not. `today` is the original engine. `frame` is **a model** of the best change on the
current design, a time-travel fork that accepts a new definition and keeps what finished before the
first changed step. All four gave identical outputs in every row.

| Edit | today | frame (model) | content | eager |
| --- | --- | --- | --- | --- |
| Repair a failed review | 22 calls, 3.68 s | 2, 0.96 s | 2, 0.96 s | 2, 0.96 s |
| Add a final step | 23, 3.84 s | 1, 0.48 s | 1, 0.48 s | 1, 0.48 s |
| Reword one of six branches | 22, 3.68 s | 14, 2.11 s | 4, 2.17 s | 4, 2.01 s |
| Reword a scan, same finding | 22, 3.68 s | 22, 3.77 s | 1, 0.75 s | 1, 0.73 s |
| Reword the design | 22, 3.68 s | 15, 2.58 s | 15, 3.33 s | 15, 2.66 s |
| Raise concurrency only | 22, 3.65 s | 0, 0.30 s | 0, 0.30 s | 0, 0.30 s |
| Adverse: every answer changes | 22, 3.67 s | 22, 3.76 s | 17, 4.32 s | 17, 3.48 s |
| Adverse: 30-step chain, first changed | 30, 2.78 s | 30, 2.88 s | 30, 4.84 s | 30, 2.93 s |
| Adverse: 200 instant steps, last changed | 200, 1.64 s | 4, 2.03 s | 1, 2.00 s | 1, 1.98 s |

The last two rows are slower than today. With `eager`, planning and seeding cost 0.15 and 0.34 s there,
which pays off only when calls are slow. `content` also loses parallel work to its extra waves: 0.65 s
when every answer changes and 2.06 s on the chain. `frame` already gets most of the benefit when the edit is at the end. Killing
the planner and engine with SIGKILL midway and asking again repeated only the 4 calls in flight.

## Checks

```sh
python3 test_continue.py /path/to/smithers-blood --cases 60
# with the benchmark host, and a second build whose agent-sim version is "2":
python3 test_continue.py HOST_V1 --cases 500 --seed 90000 --other-host HOST_V2
python3 bench.py HOST_V1 --reps 3 --scale 0.4
```

To build `HOST_V1`, apply `bench-host.diff` to a scratch copy of the repository with `patch -p1` and run
`blood build`. It adds the simulated call to the example action table and leaves the engine alone. For
`HOST_V2`, also change that action's version to `"2"`.

The random test edits a random workflow, runs it from scratch on the engine, and requires the
continuation to give the same outputs while making exactly the calls an independent count says are new.
Negative controls: reuse rules that ignore dependency values, inputs or the action are caught, a rule
without the version check reuses stale work, and unlabelled partial seeds are mistaken for calls.

## Decision: EXPERIMENT

Keep the engine and SQLite. The gain comes from what identifies a result, not from another runtime.
Move this rule into the engine's dispatch, where waves and seeding calls disappear, if on at least 20
real edits of real agent workflows it makes at most half the calls of a rerun, and at most three
quarters of the calls of the `frame` fork, with no wrong result in 1,000 differential cases. Build the simpler `frame` fork instead if the
median saving over it is under 10%. Drop reuse altogether on any output that a from-scratch run of a
deterministic flow would not give.

## Limits

- Unmeasured: real model calls, real edits, dollars, macOS, runs over 200 steps, and WAL databases.
- A handler that reads files, the clock, or its run ID can give a stale answer. The engine has no
  declaration for that. Renaming a step also repeats it, because handlers see step IDs.
- A changed action version discards the whole source run, since the engine exposes one key per run.
- From an unfinished source run, only action results, named events and pure steps are read.
- The edited definition and any recorded approvals must fit the engine's 2 MiB request limit.
- Recorded waits, children and races appear in the new run as `system/succeed` with the old value.
- It drives through the `workflow-example` command, so another host needs that one name changed.
