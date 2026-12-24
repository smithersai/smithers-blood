import Std

namespace Smithers.TimeTravelRewindAudit

inductive Status
  | active
  | completed
  | failed
  deriving DecidableEq

structure Wait where
  reason : Option String
  wake : Option Nat
  token : Option String
  request : Option String

structure Fence where
  audit : String
  saved : Wait

structure Run where
  wait : Wait
  fence : Option Fence
  live : Bool
  claimed : Bool

/-- claim_audit_wait runs with the single SQLite writer lock. The
    saved projection includes all four original waiting fields. -/
def acquire (run : Run) (id : String) : Option Run :=
  if run.live || run.claimed || run.fence.isSome then none
  else some { run with
    wait := ⟨some "quarantine", none, some ("time-travel:" ++ id), none⟩,
    fence := some ⟨id, run.wait⟩ }

def eligible (run : Run) : Prop := run.fence = none

theorem active_owner_prevents_an_audit (run : Run) (id : String) (active : run.live = true) :
    acquire run id = none := by simp [acquire, active]

theorem an_existing_claim_prevents_an_audit (run : Run) (id : String) (claimed : run.claimed = true) :
    acquire run id = none := by simp [acquire, claimed]

theorem an_existing_audit_prevents_a_second_claim (run : Run) (id : String)
    (existing : run.fence = some existingFence) : acquire run id = none := by
  simp [acquire, existing]

theorem new_quarantine_preserves_the_old_wait_and_blocks_admission (run held : Run) (id : String)
    (acquired : acquire run id = some held) :
    held.fence = some ⟨id, run.wait⟩ ∧ ¬ eligible held := by
  by_cases busy : run.live || run.claimed || run.fence.isSome
  · simp [acquire, busy] at acquired
  · simp [acquire, busy] at acquired
    subst held
    simp [eligible]

/-- The SQL finish updates the run only while the audit owns the
    time-travel marker. Failed compensation restores; success clears. -/
def settle (run : Run) (id : String) (status : Status) : Run :=
  match run.fence with
  | some fence =>
    if fence.audit = id ∧ status ≠ .active then
      { run with wait := if status = .failed then fence.saved else ⟨none, none, none, none⟩,
                 fence := none }
    else run
  | none => run

theorem another_audit_cannot_restore_a_wait (run : Run) (fence : Fence) (id : String) (status : Status)
    (held : run.fence = some fence) (different : fence.audit ≠ id) :
    settle run id status = run := by simp [settle, held, different]

theorem a_diagnostic_patch_does_not_release_a_wait (run : Run) (id : String) :
    settle run id .active = run := by
  cases held : run.fence <;> simp [settle, held]

theorem failed_rewind_restores_the_exact_wait (run : Run) (fence : Fence)
    (held : run.fence = some fence) :
    (settle run fence.audit .failed).wait = fence.saved := by simp [settle, held]

theorem completed_rewind_releases_the_quarantine (run : Run) (fence : Fence)
    (held : run.fence = some fence) :
    (settle run fence.audit .completed).fence = none ∧
      (settle run fence.audit .completed).wait = ⟨none, none, none, none⟩ := by
  simp [settle, held]

/-- SQL errors abort both the audit row and its run projection. The
    transaction guard holds until SQLite commits or rolls back. -/
def publish (prior next : Run × Status) (success : Bool) : Run × Status :=
  if success then next else prior

theorem an_update_failure_preserves_both_prior_values (prior next : Run × Status) :
    publish prior next false = prior := rfl

theorem commit_publishes_the_audit_and_run_together (prior next : Run × Status) :
    publish prior next true = next := rfl

end Smithers.TimeTravelRewindAudit
