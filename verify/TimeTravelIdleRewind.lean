import Std
import Init.Omega

namespace Smithers.TimeTravelIdleRewind

structure Head where
  generation : Nat
  tail : Nat
  deriving DecidableEq

def advance (head : Head) (cut : Nat) : Head :=
  ⟨head.generation + 1, cut⟩

/-- The expected generation fences rewrites that re-create the same tail.
    native_rewind_matches checks both coordinates inside the write transaction. -/
theorem a_repopulated_tail_cannot_authorize_a_stale_rewind (head : Head) :
    head ≠ ⟨head.generation + 1, head.tail⟩ := by
  intro equal
  have conflict := congrArg Head.generation equal
  simp at conflict

theorem an_observation_below_the_ceiling_can_advance (head : Head) (cut ceiling : Nat)
    (fits : head.generation < ceiling) : (advance head cut).generation ≤ ceiling := by
  simp [advance] at *
  omega

structure Receipt where
  run : String
  frame : Nat
  original : Head
  archived : Nat
  deriving DecidableEq

structure Stored where
  live : Head
  suspended : Bool
  archive : Option Receipt
  audit : Option Receipt

/-- Abstracts rewind_idle_workflow after its SQLite lock. The commit flag
    represents successful suffix movement, parking, receipt insertion and COMMIT.
    The existing audit is immutable here. SQLite rolls back unsuccessful writes. -/
def publish (pre : Stored) (operation : Receipt) (eligible commit : Bool) : Stored :=
  if pre.audit.isNone && decide (pre.live = operation.original) && eligible && commit then
    { live := advance pre.live operation.frame, suspended := true, archive := some operation, audit := some operation }
  else pre

theorem a_late_failure_keeps_the_complete_preimage (pre : Stored) (operation : Receipt)
    (eligible : Bool) : publish pre operation eligible false = pre := by
  simp [publish]

theorem an_owned_or_ineligible_run_stays_unchanged (pre : Stored) (operation : Receipt)
    (commit : Bool) : publish pre operation false commit = pre := by
  simp [publish]

theorem a_matching_head_and_a_successful_commit_publish_all_three_changes
    (pre : Stored) (operation : Receipt) (vacant : pre.audit = none)
    (matched : pre.live = operation.original) :
    (publish pre operation true true).live = advance pre.live operation.frame ∧
    (publish pre operation true true).suspended = true ∧
    (publish pre operation true true).archive = some operation ∧
    (publish pre operation true true).audit = some operation := by
  simp [publish, vacant, matched]

theorem a_different_audit_id_with_a_stale_expected_head_cannot_publish (pre : Stored) (operation : Receipt)
    (eligible commit : Bool) (moved : pre.live ≠ operation.original) :
    publish pre operation eligible commit = pre := by
  simp [publish, moved]

theorem repeating_an_already_committed_audit_cannot_publish_again (pre : Stored) (operation saved : Receipt)
    (existing : pre.audit = some saved) (eligible commit : Bool) :
    publish pre operation eligible commit = pre := by
  simp [publish, existing]

structure Query where
  run : String
  frame : Nat
  original : Head

/-- Models prior_native_rewind. The caller addresses an exact audit by id.
    The archived tail and row count must come from the old generation. -/
def readReceipt (query : Query) (saved : Receipt) (archiveHead : Option Head)
    (archiveCount currentGeneration : Nat) : Option Nat :=
  if query.run = saved.run ∧ query.frame = saved.frame ∧ query.original = saved.original ∧
      archiveHead = some saved.original ∧ archiveCount = saved.archived ∧
      saved.original.generation < currentGeneration then
    some (saved.original.generation + 1)
  else none

theorem a_receipt_is_available_after_additional_rewinds (saved : Receipt) (newGeneration : Nat)
    (advanced : saved.original.generation < newGeneration) :
    readReceipt ⟨saved.run, saved.frame, saved.original⟩ saved (some saved.original) saved.archived newGeneration =
      some (saved.original.generation + 1) := by
  simp [readReceipt, advanced]

theorem a_missing_archive_cannot_satisfy_a_receipt (query : Query) (saved : Receipt)
    (count current : Nat) : readReceipt query saved none count current = none := by
  simp [readReceipt]

theorem an_archive_from_another_generation_is_invalid (query : Query) (saved : Receipt)
    (archive : Head) (wrong : archive.generation ≠ saved.original.generation)
    (count current : Nat) : readReceipt query saved (some archive) count current = none := by
  have unequal : archive ≠ saved.original := fun equal => wrong (congrArg Head.generation equal)
  simp [readReceipt, unequal]

end Smithers.TimeTravelIdleRewind
