# What can move the safe head?

These tests take the four Stage 7 lifecycle tables as expected outputs. They build Blood states and call the production reducers and classifier. A refusal must leave the safe head where it was. A retry after a crash may recover a lease, but it must never publish the same intent twice.

| Reference | Rows | What a discrepancy means |
| --- | ---: | --- |
| [Chain](src/derive_v4_lifecycle_tests.blood) | 96 | The decision changed when the epoch, required labels, proof coverage or an open trap changed. |
| [Lock](src/derive_v4_lifecycle_lock_tests.blood) | 36 | A writer, delivery or captured generation was treated differently. |
| [CacheTriage](src/derive_v4_lifecycle_cache_tests.blood) | 32 | Quarantine, incident handling or a new measurement disagreed for one of the two cache sources. |
| [Entitlement](../factory/src/lifecycle_entitlement_tests.blood) | 192 | The rule for omitting low-risk work changed. Four rows permit omission. The CLI also checks unit selection below and exactly at the cutoff. |

The mutation tests deliberately vary one condition at a time. With zero-based indexing, removing the epoch, label or trap check changes rows 47, 71 or 83 of Chain. Dropping delivery deduplication changes Lock row 31. Allowing silence to suppress catastrophic signals changes CacheTriage rows 12–15 and 28–31. The cold-proof test isolates reuse for each source and tip pair.

## Reproduce

Run from the workspace root. The normal suite samples the event scheduler and also runs trace 63, which recovers a lost lease. For a longer run, use a seed range. Blood seed 0 corresponds to TypeScript trace 1.

```sh
blood test --guard --engine native -k P40 packages/ci/chain/src packages/ci/factory/src
blood test --engine native packages/ci/chain/src -k 'P40 seeded' --seeds 0:128
blood build ci.main -o dist/smithers-ci
python3 -B packages/ci/factory/test/lifecycle_reference.py dist/smithers-ci
```

Each trace draws 100 events from 17 possible events. An event that is disabled in the current state consumes its draw. Every trace checks the enabled steps and the progress condition. Traces 1–8 and 63 also compare the exact enabled offsets and five witness flags to the TypeScript reducer. The settlement flag checks a safe tip without an incident in this model. It does not consult a live factory.

Pass `--upstream /path/to/packages/ci` to the [reference script](../factory/test/lifecycle_reference.py) to compare all 356 literals with the separately generated Lean rows. It checks both the fixture and enumeration file against pinned SHA-256 values before comparing. The default invocation needs neither Lean nor the upstream checkout. A passing table comparison establishes agreement on those inputs. It does not prove equivalence for arbitrary histories or authorize a release.

### Reproduce the longer runs

Use a disposable copy of the workspace. These two extra cases take minutes on a single worker and stay out of normal test discovery. The [range case](test/derive_v4_lifecycle_range_tests.blood.in) runs 10,000 schedules in one process. It checks a million draws in total and requires all five witnesses. The [breadth-first case](test/derive_v4_lifecycle_exhaustive_tests.blood.in) tries each of 17 events in every reachable class.

```sh
set -eu
export BLOOD_JOBS=1
dir=packages/ci/chain
for kind in range exhaustive; do
  file="derive_v4_lifecycle_${kind}_tests.blood"
  filter="P40 million"
  if [ "$kind" = exhaustive ]; then filter="P40 exhaustive"; fi
  test ! -e "$dir/src/$file"
  cp "$dir/test/$file.in" "$dir/src/$file"
  blood --frozen test --engine native --release --timeout 1800 "$dir/src" -k "$filter"
  rm "$dir/src/$file"
done
```

The bounded exploration allows four commits, one trap, two moves and two acquisitions. It explores no fence edges. The independent progress check may fence once before presenting a good proof. The reference has 27,287 reachable classes across 25 layers, 41,145 enabled transitions, 7,322 line states and 7,694 idle tips eligible for the progress check. The test also matches the width of each layer and counts for each event. Simulated crashes and deliveries exercise reducer rules only. Storage atomicity, real-time expiry and the factory settlement decision require their own tests.
